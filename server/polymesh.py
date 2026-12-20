"""
Fast OpenFOAM polyMesh / field reader (ascii, binary, gzip) built on numpy,
plus visualisation geometry: boundary surfaces, exact plane slices,
crinkle/clip cell-subset surfaces, cell sets and probe statistics.
"""

from __future__ import annotations

import copy
import gzip
import os
import re
import threading
import time
from collections import OrderedDict

import numpy as np

import foamdict as fd

# ----------------------------------------------------------------------------
# low-level file reading
# ----------------------------------------------------------------------------

_HDR_RE = re.compile(rb"FoamFile\s*\{(.*?)\}", re.S)


def _open_bytes(path):
    if os.path.exists(path):
        if path.endswith(".gz"):
            with gzip.open(path, "rb") as f:
                return f.read()
        with open(path, "rb") as f:
            return f.read()
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rb") as f:
            return f.read()
    raise FileNotFoundError(path)


def exists(path):
    return os.path.exists(path) or os.path.exists(path + ".gz")


def mtime(path):
    for p in (path, path + ".gz"):
        if os.path.exists(p):
            return os.path.getmtime(p)
    return 0


def split_header(data: bytes):
    m = _HDR_RE.search(data[:5000])
    hdr = {}
    if not m:
        return hdr, data
    # a quoted value may hold ';' (arch "LSB;label=64;scalar=64")
    for kv in re.finditer(rb'(\w+)\s+("[^"]*"|[^;]*);', m.group(1)):
        hdr[kv.group(1).decode()] = kv.group(2).decode(errors="replace").strip().strip('"')
    return hdr, data[m.end():]


def _strip_comments(b: bytes):
    if b"/*" in b:
        b = re.sub(rb"/\*.*?\*/", b" ", b, flags=re.S)
    if b"//" in b:
        b = re.sub(rb"//[^\n]*", b" ", b)
    return b


def _arch(hdr):
    a = hdr.get("arch", "")
    lab, sca = 4, 8
    m = re.search(r"label=(\d+)", a)
    if m:
        lab = int(m.group(1)) // 8
    m = re.search(r"scalar=(\d+)", a)
    if m:
        sca = int(m.group(1)) // 8
    return lab, sca


_TRANS = bytes.maketrans(b"()", b"  ")
_WS = re.compile(rb"\s")


def _parse_numbers(b: bytes, dtype):
    s = b.translate(_TRANS)
    # np.fromstring(sep=" ") is ~5 us/number and degrades on 100 MB inputs (a 1M-cell ascii mesh took 100 s);
    # splitting + converting in ~4 MB chunks is 5-20x faster and keeps the peak memory small.
    CH = 4_000_000
    parts = []
    pos, n = 0, len(s)
    while pos < n:
        end = min(n, pos + CH)
        if end < n:
            m = _WS.search(s, end)
            end = n if m is None else m.start()
        toks = s[pos:end].split()
        if dtype == np.int64:
            parts.append(np.array(toks, dtype=np.int64))
        else:
            parts.append(np.array(list(map(float, toks)), dtype=np.float64))
        pos = end
    if not parts:
        return np.zeros(0, dtype=dtype)
    return parts[0] if len(parts) == 1 else np.concatenate(parts)


def _find_count_list(body: bytes, pos=0):
    """Locate 'N (' after pos. Returns (N, index of '(')."""
    m = re.compile(rb"(\d+)\s*\(").search(body, pos)
    if not m:
        # empty list form "0()" or "()"
        raise ValueError("list not found")
    return int(m.group(1)), m.end() - 1


def _read_list_ascii(body, start_paren, n, ncomp, dtype):
    if n == 0:
        end = body.find(b")", start_paren) + 1
        return np.zeros((0, ncomp) if ncomp > 1 else 0, dtype=dtype), end
    if ncomp == 1:
        end = body.find(b")", start_paren + 1)
        arr = _parse_numbers(body[start_paren + 1:end], dtype)
        return arr, end + 1
    # compound: find closing of the n-th group
    m = re.compile(rb"\)\s*\)").search(body, start_paren + 1)
    end = m.end()
    arr = _parse_numbers(body[start_paren + 1:end - 1], dtype).reshape(-1, ncomp)
    return arr, end


def _read_list_binary(body, start_paren, n, ncomp, dtype, size):
    a = start_paren + 1
    nbytes = n * ncomp * size
    raw = body[a:a + nbytes]
    if dtype == np.int64:
        arr = np.frombuffer(raw, dtype=np.int32 if size == 4 else np.int64).astype(np.int64)
    else:
        arr = np.frombuffer(raw, dtype=np.float64 if size == 8 else np.float32).astype(np.float64)
    if ncomp > 1:
        arr = arr.reshape(-1, ncomp)
    return arr, a + nbytes + 1


def read_list_file(path, ncomp=1, dtype=np.float64):
    data = _open_bytes(path)
    hdr, body = split_header(data)
    binary = hdr.get("format", "ascii") == "binary"
    lab, sca = _arch(hdr)
    if not binary:
        body = _strip_comments(body)
    n, p = _find_count_list(body)
    if binary:
        return hdr, _read_list_binary(body, p, n, ncomp, dtype, lab if dtype == np.int64 else sca)[0]
    return hdr, _read_list_ascii(body, p, n, ncomp, dtype)[0]


_FACE_HEAD = re.compile(rb"\s*(\d+)\s*\(")


def _read_face_list_binary(body, start_paren, n, lab):
    """Binary faceList (cfMesh writes faces this way): N ( k(<k raw labels>) k(...) ... ), each face's size in ascii
    and its labels as k*lab raw bytes. Returns (offsets[F+1], verts) as int64 arrays."""
    sizes = np.empty(n, np.int64)
    chunks = []
    pos = start_paren + 1
    match = _FACE_HEAD.match
    for f in range(n):
        m = match(body, pos)
        if not m:
            raise ValueError(f"binary faceList: face {f} not found")
        k = int(m.group(1))
        a = m.end()
        b = a + k * lab
        if body[b:b + 1] != b")":
            raise ValueError(f"binary faceList: face {f} is not closed")
        chunks.append(body[a:b])
        sizes[f] = k
        pos = b + 1
    offs = np.zeros(n + 1, np.int64)
    np.cumsum(sizes, out=offs[1:])
    verts = np.frombuffer(b"".join(chunks), dtype=np.int32 if lab == 4 else np.int64).astype(np.int64)
    return offs, verts


def read_faces(path):
    """Returns (offsets[F+1], verts) as int64 arrays."""
    data = _open_bytes(path)
    hdr, body = split_header(data)
    binary = hdr.get("format", "ascii") == "binary"
    lab, _ = _arch(hdr)
    cls = hdr.get("class", "faceList")
    if not binary:
        body = _strip_comments(body)
    if cls == "faceCompactList":
        n1, p1 = _find_count_list(body)
        if binary:
            offs, end = _read_list_binary(body, p1, n1, 1, np.int64, lab)
        else:
            offs, end = _read_list_ascii(body, p1, n1, 1, np.int64)
        n2, p2 = _find_count_list(body, end)
        if binary:
            verts, _ = _read_list_binary(body, p2, n2, 1, np.int64, lab)
        else:
            verts, _ = _read_list_ascii(body, p2, n2, 1, np.int64)
        return offs.astype(np.int64), verts.astype(np.int64)
    if binary:
        n, p = _find_count_list(body)
        return _read_face_list_binary(body, p, n, lab)
    # ascii faceList: N ( k(a b c) ... )
    n, p = _find_count_list(body)
    end = body.rfind(b")")
    flat = _parse_numbers(body[p + 1:end], np.int64)
    if n == 0:
        return np.zeros(1, np.int64), np.zeros(0, np.int64)
    # fast path: all faces have same size
    k0 = int(flat[0])
    if len(flat) == n * (k0 + 1):
        m = flat.reshape(n, k0 + 1)
        if np.all(m[:, 0] == k0):
            offs = np.arange(n + 1, dtype=np.int64) * k0
            return offs, m[:, 1:].ravel().copy()
    fl = flat.tolist()
    sizes = np.empty(n, np.int64)
    i = 0
    for f in range(n):
        k = fl[i]
        sizes[f] = k
        i += k + 1
    offs = np.zeros(n + 1, np.int64)
    np.cumsum(sizes, out=offs[1:])
    mask = np.ones(len(flat), bool)
    heads = offs[:-1] + np.arange(n)
    mask[heads] = False
    return offs, flat[mask]


def read_boundary(path):
    doc = fd.load(path)
    j = doc.to_json()
    lst = j.get("__list__", [])
    out = []
    for it in lst if isinstance(lst, list) else []:
        if not isinstance(it, dict):
            continue
        name = it.get("__name__")
        b = {"name": name, "type": it.get("type", "patch"),
             "nFaces": int(it.get("nFaces", "0")), "startFace": int(it.get("startFace", "0"))}
        g = it.get("inGroups")
        if g:
            b["inGroups"] = re.findall(r"[\w.:-]+", g.split("(", 1)[-1]) if "(" in g else [g]
        for k in ("neighbourPatch", "neighbProcNo", "myProcNo", "transform"):
            if k in it:
                b[k] = it[k]
        out.append(b)
    return out


# ----------------------------------------------------------------------------
# Mesh
# ----------------------------------------------------------------------------

class Mesh:
    def __init__(self, mesh_dir):
        t0 = time.time()
        self.dir = mesh_dir
        hdr, self.points = read_list_file(os.path.join(mesh_dir, "points"), 3, np.float64)
        self.offs, self.verts = read_faces(os.path.join(mesh_dir, "faces"))
        ohdr, owner = read_list_file(os.path.join(mesh_dir, "owner"), 1, np.int64)
        self.owner = owner.astype(np.int64)
        _, neigh = read_list_file(os.path.join(mesh_dir, "neighbour"), 1, np.int64)
        neg = np.flatnonzero(neigh < 0)
        if len(neg):
            # one entry per face with -1 for boundary faces (cfMesh writes it so): like OpenFOAM's polyMesh, the
            # internal faces are the ones before the first negative entry
            neigh = neigh[:neg[0]]
        self.neighbour = neigh.astype(np.int64)
        self.boundary = read_boundary(os.path.join(mesh_dir, "boundary"))
        note = ohdr.get("note", "")
        m = re.search(r"nCells:\s*(\d+)", note)
        if m:
            self.nCells = int(m.group(1))
        else:
            self.nCells = int(max(self.owner.max(initial=-1), self.neighbour.max(initial=-1)) + 1)
        self.nFaces = len(self.offs) - 1
        self.nInternal = len(self.neighbour)
        self.sizes = np.diff(self.offs)
        self._cc = None
        self._fc = None
        self._sf = None
        self._cv = None
        self._pcells = None
        self.load_time = time.time() - t0

    def moved(self, points_path):
        """The same topology with the points of another time (moving mesh: <time>/polyMesh/points)."""
        m = copy.copy(self)
        _, m.points = read_list_file(points_path, 3, np.float64)
        if len(m.points) != len(self.points):
            raise ValueError(f"{points_path}: {len(m.points)} nokta, mesh'te {len(self.points)}")
        m._cc = m._fc = m._sf = m._cv = m._grid = None    # geometry caches (topology ones are shared)
        return m

    # ---- geometry helpers --------------------------------------------------
    def bounds(self):
        if len(self.points) == 0:
            return [0, 0, 0], [0, 0, 0]
        return self.points.min(0).tolist(), self.points.max(0).tolist()

    def _face_geometry(self):
        """OpenFOAM-consistent face centres (area-weighted triangle centroids) and area vectors."""
        nF = self.nFaces
        fc = np.zeros((nF, 3))
        sf = np.zeros((nF, 3))
        starts = self.offs[:-1]
        for k in np.unique(self.sizes):
            if k < 3:
                continue
            sel_all = np.nonzero(self.sizes == k)[0]
            for c0 in range(0, len(sel_all), 200000):
                sel = sel_all[c0:c0 + 200000]
                if k == 3:
                    P = self.points[self.verts[starts[sel][:, None] + np.arange(3)[None, :]]]    # (n,3,3)
                    fc[sel] = P.mean(1)
                    sf[sel] = 0.5 * np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
                    continue
                # general polygon: sum of triangles (edge j, face-average point); per-vertex loop over contiguous
                # (n,3) arrays is several times faster than (n,k,3) reductions on large meshes
                Pv = [self.points[self.verts[starts[sel] + j]] for j in range(k)]
                pa = Pv[0].copy()
                for j in range(1, k):
                    pa += Pv[j]
                pa /= k
                nsum = np.zeros((len(sel), 3))
                asum = np.zeros(len(sel))
                cacc = np.zeros((len(sel), 3))
                for j in range(k):
                    p0, p1 = Pv[j], Pv[(j + 1) % k]
                    e = p1 - p0
                    d = pa - p0
                    n0 = e[:, 1] * d[:, 2] - e[:, 2] * d[:, 1]
                    n1 = e[:, 2] * d[:, 0] - e[:, 0] * d[:, 2]
                    n2 = e[:, 0] * d[:, 1] - e[:, 1] * d[:, 0]
                    a = np.sqrt(n0 * n0 + n1 * n1 + n2 * n2)
                    nsum[:, 0] += n0
                    nsum[:, 1] += n1
                    nsum[:, 2] += n2
                    asum += a
                    cacc += a[:, None] * (p0 + p1 + pa)
                good = asum > 1e-300
                cen = cacc / np.where(good, asum, 1.0)[:, None] / 3.0
                fc[sel] = np.where(good[:, None], cen, pa)
                sf[sel] = 0.5 * nsum
        self._fc, self._sf = fc, sf

    def face_centres(self):
        if self._fc is None:
            self._face_geometry()
        return self._fc

    def face_areas(self):
        """Face area vectors (OpenFOAM convention: owner → neighbour / outward on boundaries)."""
        if self._sf is None:
            self._face_geometry()
        return self._sf

    def cell_centres(self):
        if self._cc is None:
            self._cell_geometry()
        return self._cc

    def _cell_geometry(self):
        """Volume-weighted pyramid decomposition exactly like primitiveMesh::makeCellCentresAndVols."""
        fc, sf = self.face_centres(), self.face_areas()
        nC, nI = self.nCells, self.nInternal
        own, nei = self.owner, self.neighbour
        cnt = np.bincount(own, minlength=nC) + np.bincount(nei, minlength=nC)
        est = np.zeros((nC, 3))
        for k in range(3):
            est[:, k] = np.bincount(own, fc[:, k], nC) + np.bincount(nei, fc[:nI, k], nC)
        est /= np.maximum(cnt, 1)[:, None]
        vo = np.einsum("ij,ij->i", sf, fc - est[own])
        vn = np.einsum("ij,ij->i", sf[:nI], est[nei] - fc[:nI])
        pco = 0.75 * fc + 0.25 * est[own]
        pcn = 0.75 * fc[:nI] + 0.25 * est[nei]
        vol = np.bincount(own, vo, nC) + np.bincount(nei, vn, nC)
        cc = np.zeros((nC, 3))
        for k in range(3):
            cc[:, k] = np.bincount(own, vo * pco[:, k], nC) + np.bincount(nei, vn * pcn[:, k], nC)
        good = np.abs(vol) > 1e-300
        cc[good] /= vol[good][:, None]
        cc[~good] = est[~good]
        self._cc = cc
        self._cv = vol / 3.0

    def cell_volumes(self):
        if self._cv is None:
            self._cell_geometry()
        return self._cv

    def _build_grid(self):
        """Uniform bin grid over the cell centres (about 2 cells per bin) for nearest-cell queries."""
        cc = self.cell_centres()
        lo, hi = cc.min(0), cc.max(0)
        ext = np.maximum(hi - lo, 1e-12)
        # axes that are (nearly) flat - 2D / wedge meshes - get a single bin and do not take part in the bin size
        active = ext > 1e-6 * ext.max()
        nact = int(active.sum())
        h = (np.prod(ext[active]) / max(len(cc) / 2.0, 1.0)) ** (1.0 / nact)
        dims = np.where(active, np.clip(np.ceil(ext / max(h, 1e-300)), 1, 512), 1).astype(np.int64)
        ijk = np.minimum(((cc - lo) / ext * dims).astype(np.int64), dims - 1)
        key = (ijk[:, 0] * dims[1] + ijk[:, 1]) * dims[2] + ijk[:, 2]
        order = np.argsort(key, kind="stable")
        nbins = int(dims.prod())
        start = np.zeros(nbins + 1, np.int64)
        np.cumsum(np.bincount(key, minlength=nbins), out=start[1:])
        self._grid = {"lo": lo, "ext": ext, "dims": dims, "order": order, "start": start, "h": ext / dims}

    def nearest_cells(self, pts):
        """Exact nearest cell centre for each query point -> (index, distance). Grid-binned: ~O(1) per point."""
        if getattr(self, "_grid", None) is None:
            self._build_grid()
        g = self._grid
        cc = self.cell_centres()
        pts = np.atleast_2d(np.asarray(pts, float))
        dims, lo, ext, hcell = g["dims"], g["lo"], g["ext"], g["h"]
        idx = np.empty(len(pts), np.int64)
        dist = np.empty(len(pts))
        act = dims > 1
        # bins along a single-bin axis are all visited at r=0, so only the other axes bound the unseen distance
        hmin = float(hcell[act].min()) if act.any() else float("inf")
        for n, P in enumerate(pts):
            c0 = np.clip(np.floor((P - lo) / ext * dims).astype(np.int64), 0, dims - 1)
            best_d, best_i = np.inf, -1
            r = 0
            while True:
                a = np.maximum(c0 - r, 0)
                b = np.minimum(c0 + r, dims - 1)
                cand = []
                for i in range(a[0], b[0] + 1):
                    for j in range(a[1], b[1] + 1):
                        # on shells only the boundary cells are new; for r>0 skip interior k-range
                        if r == 0 or i in (c0[0] - r, c0[0] + r) or j in (c0[1] - r, c0[1] + r):
                            ks = range(a[2], b[2] + 1)
                        else:
                            ks = [k for k in (c0[2] - r, c0[2] + r) if 0 <= k < dims[2]]
                        if not ks:
                            continue
                        base = (i * dims[1] + j) * dims[2]
                        if r == 0 or i in (c0[0] - r, c0[0] + r) or j in (c0[1] - r, c0[1] + r):
                            s0, s1 = g["start"][base + a[2]], g["start"][base + b[2] + 1]
                            if s1 > s0:
                                cand.append(g["order"][s0:s1])
                        else:
                            for k in ks:
                                s0, s1 = g["start"][base + k], g["start"][base + k + 1]
                                if s1 > s0:
                                    cand.append(g["order"][s0:s1])
                if cand:
                    ci = np.concatenate(cand)
                    d = ((cc[ci] - P) ** 2).sum(1)
                    m = int(d.argmin())
                    if d[m] < best_d * best_d if best_d < np.inf else True:
                        best_d, best_i = float(np.sqrt(d[m])), int(ci[m])
                # everything within r bins has been seen: anything unseen is farther than r * hmin
                if best_i >= 0 and (not act.any() or best_d <= r * hmin):
                    break
                if (a == 0).all() and (b == dims - 1).all():
                    break
                r += 1
            idx[n], dist[n] = best_i, best_d
        return idx, dist

    def patch_faces(self, name):
        b = self.patch(name)
        if not b:
            return np.zeros(0, np.int64)
        return np.arange(b["startFace"], b["startFace"] + b["nFaces"], dtype=np.int64)

    def patch(self, name):
        for b in self.boundary:
            if b["name"] == name:
                return b
        return None

    def stats(self):
        mn, mx = self.bounds()
        sizes = self.sizes
        return {
            "nPoints": int(len(self.points)), "nFaces": int(self.nFaces),
            "nInternalFaces": int(self.nInternal), "nCells": int(self.nCells),
            "bounds": [mn, mx],
            "faceSizes": {"tri": int((sizes == 3).sum()), "quad": int((sizes == 4).sum()),
                          "poly": int((sizes > 4).sum())},
            "patches": [{k: v for k, v in b.items()} for b in self.boundary],
            "loadTime": round(self.load_time, 3),
        }

    def is2D(self):
        return any(b["type"] == "empty" for b in self.boundary)

    # ---- triangulation -----------------------------------------------------
    def triangulate(self, face_ids):
        """Fan-triangulate faces. Returns (tris[n,3] global point ids, tri_face[n] index into face_ids)."""
        face_ids = np.asarray(face_ids, dtype=np.int64)
        starts = self.offs[face_ids]
        sizes = self.offs[face_ids + 1] - starts
        tris, tf = [], []
        for k in np.unique(sizes):
            if k < 3:
                continue
            sel = np.nonzero(sizes == k)[0]
            st = starts[sel]
            v0 = self.verts[st]
            for j in range(1, k - 1):
                tris.append(np.stack([v0, self.verts[st + j], self.verts[st + j + 1]], 1))
                tf.append(sel)
        if not tris:
            return np.zeros((0, 3), np.int64), np.zeros(0, np.int64)
        return np.concatenate(tris), np.concatenate(tf)

    def face_edges(self, face_ids):
        face_ids = np.asarray(face_ids, dtype=np.int64)
        starts = self.offs[face_ids]
        sizes = self.offs[face_ids + 1] - starts
        es = []
        for k in np.unique(sizes):
            sel = np.nonzero(sizes == k)[0]
            st = starts[sel]
            for j in range(k):
                es.append(np.stack([self.verts[st + j], self.verts[st + (j + 1) % k]], 1))
        if not es:
            return np.zeros((0, 2), np.int64)
        e = np.concatenate(es)
        e.sort(axis=1)
        key = e[:, 0] * (len(self.points) + 1) + e[:, 1]
        _, idx = np.unique(key, return_index=True)
        return e[idx]

    # ---- point interpolation --------------------------------------------------
    def cell_to_point(self, cell_vals, patch_face_vals=None):
        """Average cell values to points; boundary points take patch face values when given.
        cell_vals: (nCells,) float. patch_face_vals: dict patchName -> (nFaces,) or None."""
        nP = len(self.points)
        fid = np.repeat(np.arange(self.nFaces), self.sizes)
        own = self.owner[fid]
        w = np.bincount(self.verts, minlength=nP).astype(np.float64)
        acc = np.bincount(self.verts, cell_vals[own], nP)
        internal = fid < self.nInternal
        vi = self.verts[internal]
        acc += np.bincount(vi, cell_vals[self.neighbour[fid[internal]]], nP)
        w += np.bincount(vi, minlength=nP)
        out = acc / np.maximum(w, 1e-300)
        if patch_face_vals:
            bacc = np.zeros(nP)
            bw = np.zeros(nP)
            for b in self.boundary:
                vals = patch_face_vals.get(b["name"])
                if vals is None or b["nFaces"] == 0:
                    continue
                s = b["startFace"]
                a, e = self.offs[s], self.offs[s + b["nFaces"]]
                pv = self.verts[a:e]
                fv = np.repeat(vals, self.sizes[s:s + b["nFaces"]])
                bacc += np.bincount(pv, fv, nP)
                bw += np.bincount(pv, minlength=nP)
            m = bw > 0
            out[m] = bacc[m] / bw[m]
        return out

    # ---- slices -------------------------------------------------------------
    def slice_plane(self, origin, normal, cell_vals=None, point_vals=None):
        P = self.points
        n = np.asarray(normal, float)
        n = n / (np.linalg.norm(n) or 1.0)
        d = (P - np.asarray(origin, float)) @ n
        scale = float(np.abs(P).max() or 1.0)
        eps = 1e-12 * scale
        d = np.where(np.abs(d) < eps, eps, d)
        pos = d > 0
        a = self.verts
        nxt = np.arange(1, len(a) + 1)
        nxt[self.offs[1:] - 1] = self.offs[:-1]
        b = a[nxt]
        cross = pos[a] != pos[b]
        if not cross.any():
            return None
        fid = np.repeat(np.arange(self.nFaces), self.sizes)[cross]
        ea, eb = a[cross], b[cross]
        lo = np.minimum(ea, eb)
        hi = np.maximum(ea, eb)
        nP = len(P)
        key = lo * nP + hi
        ukey, inv = np.unique(key, return_inverse=True)
        lu, hu = ukey // nP, ukey % nP
        t = d[lu] / (d[lu] - d[hu])
        pts = P[lu] + t[:, None] * (P[hu] - P[lu])
        pv = None
        if point_vals is not None:
            pv = point_vals[lu] + t * (point_vals[hu] - point_vals[lu])
        internal = fid < self.nInternal
        cells = np.concatenate([self.owner[fid], self.neighbour[fid[internal]]])
        eids = np.concatenate([inv, inv[internal]])
        nU = len(ukey)
        pair = np.unique(cells * nU + eids)
        pc, pe = pair // nU, pair % nU
        ucell, gstart, gcount = np.unique(pc, return_index=True, return_counts=True)
        ok = gcount >= 3
        # centroid per cell
        cen = np.add.reduceat(pts[pe], gstart, axis=0) / gcount[:, None]
        gid = np.repeat(np.arange(len(ucell)), gcount)
        # in-plane basis
        u = np.cross(n, [1.0, 0, 0] if abs(n[0]) < 0.9 else [0, 1.0, 0])
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        rel = pts[pe] - cen[gid]
        ang = np.arctan2(rel @ v, rel @ u)
        order = np.lexsort((ang, gid))
        pe_s = pe[order]
        gid_s = gid[order]
        nxt_i = np.arange(1, len(pe_s) + 1)
        ends = gstart + gcount - 1
        nxt_i[ends] = gstart
        valid = ok[gid_s]
        tri = np.stack([nU + gid_s, pe_s, pe_s[nxt_i]], 1)[valid]
        verts = np.concatenate([pts, cen])
        tri_cell = ucell[gid_s[valid]]
        res = {"positions": verts.astype(np.float32), "indices": tri.astype(np.uint32).ravel(),
               "triCell": tri_cell}
        if cell_vals is not None:
            res["cellScalars"] = cell_vals[tri_cell].astype(np.float32)
        if pv is not None:
            cv = np.add.reduceat(pv[pe], gstart) / gcount
            res["pointScalars"] = np.concatenate([pv, cv]).astype(np.float32)
        # polygon edges for mesh overlay
        e1 = np.stack([pe_s, pe_s[nxt_i]], 1)[valid]
        e1.sort(axis=1)
        k2 = np.unique(e1[:, 0] * (nU + 1) + e1[:, 1])
        res["edges"] = np.stack([k2 // (nU + 1), k2 % (nU + 1)], 1).astype(np.uint32).ravel()
        return res

    def cell_mask_plane(self, origin, normal, mode="crinkle"):
        n = np.asarray(normal, float)
        n = n / (np.linalg.norm(n) or 1.0)
        d = (self.points - np.asarray(origin, float)) @ n
        if mode == "clip":
            cc = self.cell_centres()
            return ((cc - np.asarray(origin, float)) @ n) <= 0
        fmin = np.minimum.reduceat(d[self.verts], self.offs[:-1])
        fmax = np.maximum.reduceat(d[self.verts], self.offs[:-1])
        nC = self.nCells
        cmin = np.full(nC, np.inf)
        cmax = np.full(nC, -np.inf)
        np.minimum.at(cmin, self.owner, fmin)
        np.minimum.at(cmin, self.neighbour, fmin[:self.nInternal])
        np.maximum.at(cmax, self.owner, fmax)
        np.maximum.at(cmax, self.neighbour, fmax[:self.nInternal])
        return (cmin <= 0) & (cmax >= 0)

    def cellset_surface(self, mask, all_faces=False):
        """Faces bounding a cell subset. all_faces=True shows every face of selected cells (crinkle)."""
        mo = mask[self.owner]
        mn = mask[self.neighbour]
        if all_faces:
            sel_int = mo[:self.nInternal] | mn
        else:
            sel_int = mo[:self.nInternal] != mn
        sel_b = mo[self.nInternal:]
        faces = np.concatenate([np.nonzero(sel_int)[0], self.nInternal + np.nonzero(sel_b)[0]])
        # cell on the selected side of each visible face
        fc_cell = self.owner[faces].copy()
        internal = faces < self.nInternal
        fi = faces[internal]
        use_nei = ~mask[self.owner[fi]]
        tmp = fc_cell[internal]
        tmp[use_nei] = self.neighbour[fi[use_nei]]
        fc_cell[internal] = tmp
        return faces, fc_cell

    def surface_package(self, faces, face_vals=None, point_vals=None, edges=True):
        """Build an indexed renderable surface for given global faces."""
        tris, tf = self.triangulate(faces)
        used, inv = np.unique(tris.ravel(), return_inverse=True)
        res = {"positions": self.points[used].astype(np.float32),
               "indices": inv.astype(np.uint32), "nFaces": int(len(faces))}
        if face_vals is not None:
            res["cellScalars"] = np.asarray(face_vals)[tf].astype(np.float32)
        if point_vals is not None:
            res["pointScalars"] = np.asarray(point_vals)[used].astype(np.float32)
        if edges and len(faces):
            e = self.face_edges(faces)
            res["edges"] = np.searchsorted(used, e).astype(np.uint32).ravel()
        return res


# ----------------------------------------------------------------------------
# Fields
# ----------------------------------------------------------------------------

_NCOMP = {"Scalar": 1, "Vector": 3, "SymmTensor": 6, "Tensor": 9, "SphericalTensor": 1}


def field_ncomp(cls):
    for k, v in _NCOMP.items():
        if k in cls:
            return v
    return 1


def parse_field_value(text, n, ncomp):
    """Parse 'uniform X' / 'nonuniform List<T> N(...)' into an array of length n (or None)."""
    if text is None:
        return None
    if isinstance(text, bytes):
        text = text.decode("latin-1")
    t = text.strip()
    if t.startswith("uniform"):
        rest = t[7:].strip()
        nums = [float(x) for x in rest.replace("(", " ").replace(")", " ").split()] if rest else [0.0]
        if ncomp == 1:
            return np.full(n, nums[0])
        arr = np.tile(np.array(nums[:ncomp] + [0.0] * (ncomp - len(nums))), (n, 1))
        return arr
    if t.startswith("nonuniform"):
        m = re.match(r"nonuniform\s+List<(\w+)>\s*(\d+)", t)
        if not m:
            return None
        cnt = int(m.group(2))
        body = t[m.end():].strip()
        if cnt == 0:
            return np.zeros((0, ncomp)) if ncomp > 1 else np.zeros(0)
        if body.startswith("{"):   # N{value}
            inner = body[1:body.rfind("}")]
            nums = [float(x) for x in inner.replace("(", " ").replace(")", " ").split()]
            return np.tile(np.array(nums), (cnt, 1)) if ncomp > 1 else np.full(cnt, nums[0])
        arr = _parse_numbers(body.encode("latin-1", "replace"), np.float64)
        if ncomp > 1:
            arr = arr.reshape(-1, ncomp)
        return arr
    try:
        v = float(t)
        return np.full(n, v)
    except ValueError:
        return None


def _value_from_node(doc, node, n, ncomp, binary, sca=8):
    if node is None:
        return None
    if binary:
        # find blob token
        for tk in node.toks:
            if tk.kind == "blob":
                raw = doc.text[tk.start + 1:tk.end - 1].encode("latin-1")
                arr = np.frombuffer(raw, dtype=np.float64 if sca == 8 else np.float32).astype(np.float64)
                return arr.reshape(-1, ncomp) if ncomp > 1 else arr
    txt = doc.text[node.start:node.end]
    return parse_field_value(txt, n, ncomp)


class Field:
    def __init__(self, path, mesh: Mesh):
        self.path = path
        doc = fd.load(path)
        hdr = doc.header
        self.cls = hdr.get("class", "volScalarField")
        self.name = fd.unquote(hdr.get("object", os.path.basename(path)))
        self.ncomp = field_ncomp(self.cls)
        binary = doc.codec == "latin-1"
        _, sca = _arch({"arch": hdr.get("arch", "").strip('"')})
        self.dims = doc.get_text(["dimensions"], "")
        node, _, _ = doc.resolve(["internalField"])
        n = mesh.nCells if self.cls.startswith("vol") else (mesh.nFaces if self.cls.startswith("surface") else len(mesh.points))
        self.internal = _value_from_node(doc, node, n, self.ncomp, binary, sca)
        self.patches = {}
        self.patch_types = {}
        for b in mesh.boundary:
            nm = b["name"]
            pnode, _, pent = doc.resolve(["boundaryField", nm])
            if pnode is None:
                # regex / group keys
                bf = doc.resolve(["boundaryField"])[0]
                if isinstance(bf, fd.DictNode):
                    for e in bf.entries:
                        if e.kind == "dict" and (fd.key_matches(e.key, nm) or e.key in b.get("inGroups", [])):
                            pnode = e.value
            ptype = None
            val = None
            if isinstance(pnode, fd.DictNode):
                for e in pnode.entries:
                    if e.key == "type" and e.kind == "value":
                        ptype = doc.value_text(e.value)
                    if e.key == "value" and e.kind == "value":
                        val = _value_from_node(doc, e.value, b["nFaces"], self.ncomp, binary, sca)
            self.patch_types[nm] = ptype
            if val is not None and len(val) != b["nFaces"]:
                val = None
            if val is None and b["nFaces"] > 0 and self.internal is not None and len(self.internal) == mesh.nCells \
                    and ptype not in ("empty",):
                fcells = mesh.owner[b["startFace"]:b["startFace"] + b["nFaces"]]
                val = self.internal[fcells]   # zeroGradient-like fallback
            self.patches[nm] = val

    @staticmethod
    def component(arr, comp):
        if arr is None:
            return None
        if arr.ndim == 1:
            return arr
        if comp in (None, "", "mag", "magnitude"):
            return np.sqrt((arr * arr).sum(1))
        idx = {"x": 0, "y": 1, "z": 2, "xx": 0, "xy": 1, "xz": 2, "yy": 3, "yz": 4, "zz": 5}.get(comp, 0)
        if arr.shape[1] == 9:
            idx = {"xx": 0, "xy": 1, "xz": 2, "yx": 3, "yy": 4, "yz": 5, "zx": 6, "zy": 7, "zz": 8}.get(comp, 0)
        return arr[:, min(idx, arr.shape[1] - 1)]


# ----------------------------------------------------------------------------
# Case-level cache
# ----------------------------------------------------------------------------

class MeshCache:
    def __init__(self, max_meshes=3, max_fields=24):
        self.lock = threading.Lock()
        self.meshes = OrderedDict()
        self.fields = OrderedDict()
        self.moved = OrderedDict()      # <time>/polyMesh/points -> (key, mesh sharing the topology of the base mesh)
        self.max_meshes = max_meshes
        self.max_fields = max_fields

    @staticmethod
    def mesh_dir(case, time=None, region=""):
        rp = os.path.join(region) if region else ""
        if time not in (None, "", "constant"):
            d = os.path.join(case, str(time), rp, "polyMesh")
            if exists(os.path.join(d, "faces")):
                return d
        # latest time with a polyMesh (moving mesh / snappy without -overwrite)
        d = os.path.join(case, "constant", rp, "polyMesh")
        return d

    def mesh(self, case, time=None, region=""):
        d = self.mesh_dir(case, time, region)
        if time not in (None, "", "constant"):
            # moving mesh (solid body / deforming / overset motion): only <time>/polyMesh/points is written per time
            pts = os.path.join(case, str(time), region or "", "polyMesh", "points")
            if exists(pts) and os.path.dirname(pts) != d:
                return self._moved_mesh(self.mesh(case, None, region), pts)
        if not exists(os.path.join(d, "faces")):
            raise FileNotFoundError(f"Mesh bulunamadı: {d}")
        key = (d, mtime(os.path.join(d, "faces")), mtime(os.path.join(d, "points")),
               mtime(os.path.join(d, "boundary")))
        with self.lock:
            m = self.meshes.get(d)
            if m and m[0] == key:
                self.meshes.move_to_end(d)
                return m[1]
        mesh = Mesh(d)
        with self.lock:
            self.meshes[d] = (key, mesh)
            while len(self.meshes) > self.max_meshes:
                self.meshes.popitem(last=False)
        return mesh

    def _moved_mesh(self, base, pts):
        key = (pts, mtime(pts), id(base))
        with self.lock:
            m = self.moved.get(pts)
            if m and m[0] == key:
                self.moved.move_to_end(pts)
                return m[1]
        try:
            mesh = base.moved(pts)
        except (ValueError, OSError):
            return base          # point count does not match the topology: show the static mesh
        with self.lock:
            self.moved[pts] = (key, mesh)
            while len(self.moved) > 2 * self.max_meshes:
                self.moved.popitem(last=False)
        return mesh

    def field(self, case, time, name, mesh, region=""):
        p = os.path.join(case, str(time), region, name)
        if not exists(p):
            raise FileNotFoundError(f"Alan bulunamadı: {time}/{name}")
        key = (p, mtime(p), id(mesh))
        with self.lock:
            f = self.fields.get(p)
            if f and f[0] == key:
                self.fields.move_to_end(p)
                return f[1]
        fld = Field(p, mesh)
        with self.lock:
            self.fields[p] = (key, fld)
            while len(self.fields) > self.max_fields:
                self.fields.popitem(last=False)
        return fld

    def invalidate(self, case=None):
        with self.lock:
            if case is None:
                self.meshes.clear()
                self.fields.clear()
                self.moved.clear()
                return
            for d in [k for k in self.meshes if k.startswith(case)]:
                del self.meshes[d]
            for d in [k for k in self.moved if k.startswith(case)]:
                del self.moved[d]
            for d in [k for k in self.fields if k.startswith(case)]:
                del self.fields[d]


def read_set(path):
    """Read a faceSet / cellSet / pointSet file -> (class, labels)."""
    data = _open_bytes(path)
    hdr, body = split_header(data)
    binary = hdr.get("format", "ascii") == "binary"
    lab, _ = _arch(hdr)
    if not binary:
        body = _strip_comments(body)
    try:
        n, p = _find_count_list(body)
    except ValueError:
        return hdr.get("class", ""), np.zeros(0, np.int64)
    if binary:
        arr, _ = _read_list_binary(body, p, n, 1, np.int64, lab)
    else:
        arr, _ = _read_list_ascii(body, p, n, 1, np.int64)
    return hdr.get("class", ""), arr.astype(np.int64)


_ZONE_HDR = re.compile(rb"([A-Za-z_\"][^\s{}()]*)\s*\{\s*type\s+(\w+)\s*;")
_ZONE_LIST = re.compile(rb"(cellLabels|faceLabels|pointLabels|flipMap)\s+List<(\w+)>\s*(\d+)\s*([({])")


def read_zones(path):
    """Read cellZones/faceZones/pointZones -> list of {name, type, labels, flip?} (ascii or binary)."""
    data = _open_bytes(path)
    hdr, body = split_header(data)
    binary = hdr.get("format", "ascii") == "binary"
    lab, _ = _arch(hdr)
    if not binary:
        body = _strip_comments(body)
    out = []
    pos = 0
    while True:
        m = _ZONE_HDR.search(body, pos)
        if not m:
            break
        z = {"name": m.group(1).decode(errors="replace").strip('"'), "type": m.group(2).decode(), "labels": np.zeros(0, np.int64)}
        pos = m.end()
        # read up to two lists belonging to this zone
        for _ in range(2):
            lm = _ZONE_LIST.match(body, pos) or _ZONE_LIST.search(body, pos, pos + 4000)
            if not lm:
                break
            # make sure we did not run into the next zone
            nxt = _ZONE_HDR.search(body, pos, lm.start())
            if nxt:
                break
            key, ltype, n, br = lm.group(1).decode(), lm.group(2).decode(), int(lm.group(3)), lm.group(4)
            start = lm.end() - 1
            if br == b"{":
                end = body.find(b"}", start)
                val = body[start + 1:end].strip()
                arr = np.full(n, int(val) if val.lstrip(b"-").isdigit() else (1 if val in (b"true", b"1") else 0), np.int64)
                pos = end + 1
            elif ltype == "bool":
                if binary:
                    arr = np.frombuffer(body[start + 1:start + 1 + n], np.uint8).astype(np.int64)
                    pos = start + 1 + n + 1
                else:
                    end = body.find(b")", start)
                    arr = _parse_numbers(body[start + 1:end].replace(b"true", b"1").replace(b"false", b"0"), np.int64)
                    pos = end + 1
            else:
                if binary:
                    arr, pos = _read_list_binary(body, start, n, 1, np.int64, lab)
                else:
                    arr, pos = _read_list_ascii(body, start, n, 1, np.int64)
            if key == "flipMap":
                z["flip"] = arr
            else:
                z["labels"] = arr.astype(np.int64)
        out.append(z)
    return out


def time_dirs(case):
    out = []
    try:
        names = os.listdir(case)
    except OSError:
        return out
    for n in names:
        try:
            v = float(n)
        except ValueError:
            continue
        if os.path.isdir(os.path.join(case, n)):
            out.append((v, n))
    out.sort()
    return [n for _, n in out]


def field_names(case, time):
    d = os.path.join(case, time)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        p = os.path.join(d, n)
        if not os.path.isfile(p) or n.startswith("."):
            continue
        try:
            with (gzip.open(p, "rb") if n.endswith(".gz") else open(p, "rb")) as f:
                head = f.read(1500)
        except OSError:
            continue
        m = re.search(rb"class\s+(\w+)\s*;", head)
        if m and m.group(1).startswith(b"vol"):
            out.append({"name": n[:-3] if n.endswith(".gz") else n, "class": m.group(1).decode()})
    return out
