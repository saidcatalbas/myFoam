"""Surface readers (STL ascii/binary, OBJ, VTK legacy, VTP, featureEdgeMesh) and
geometric helpers (bounding boxes, closedness, inside tests, locationInMesh)."""

from __future__ import annotations

import base64
import gzip
import os
import re
import struct
import zlib
import xml.etree.ElementTree as ET

import numpy as np

import polymesh as pm


def _read(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            return f.read()
    with open(path, "rb") as f:
        return f.read()


class Surface:
    """Triangulated surface with optional named regions (STL solids / OBJ groups)."""

    def __init__(self, points, tris, region_ids=None, regions=None, name=""):
        self.points = np.asarray(points, dtype=np.float64)
        self.tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
        self.region_ids = np.zeros(len(self.tris), np.int32) if region_ids is None else np.asarray(region_ids, np.int32)
        self.regions = regions or [name or "surface"]
        self.name = name

    def bounds(self):
        if len(self.points) == 0:
            return [0, 0, 0], [0, 0, 0]
        used = self.points[np.unique(self.tris)] if len(self.tris) else self.points
        return used.min(0).tolist(), used.max(0).tolist()

    def info(self):
        mn, mx = self.bounds()
        e = self.edges_count()
        area = self.area()
        out = {
            "name": self.name, "nTriangles": int(len(self.tris)), "nPoints": int(len(self.points)),
            "bounds": [mn, mx], "size": (np.array(mx) - np.array(mn)).tolist(),
            "regions": [{"name": r, "nTriangles": int((self.region_ids == i).sum())} for i, r in enumerate(self.regions)],
            "area": area, "openEdges": e["open"], "nonManifoldEdges": e["nonManifold"],
            "closed": e["open"] == 0 and e["nonManifold"] == 0,
            "volume": self.volume() if e["open"] == 0 else None,
        }
        # signed volume (outward-normal convention: positive = normals point out); inverted = closed but normals point in
        closed = e["open"] == 0 and e["nonManifold"] == 0
        sv = self.signed_volume() if closed and len(self.tris) else None
        out["featureEdgeLength"] = self.feature_length(150.0)   # sharp edges (surfaceFeatureExtract at 150°); 0 → smooth surface, no .eMesh needed
        out["signedVolume"] = sv
        out["inverted"] = bool(closed and sv is not None and sv < 0)
        return out

    def edges_count(self):
        if len(self.tris) == 0:
            return {"open": 0, "nonManifold": 0}
        e = np.concatenate([self.tris[:, [0, 1]], self.tris[:, [1, 2]], self.tris[:, [2, 0]]])
        e.sort(axis=1)
        key = e[:, 0] * (len(self.points) + 1) + e[:, 1]
        _, cnt = np.unique(key, return_counts=True)
        return {"open": int((cnt == 1).sum()), "nonManifold": int((cnt > 2).sum())}

    def area(self):
        if len(self.tris) == 0:
            return 0.0
        p = self.points
        a, b, c = p[self.tris[:, 0]], p[self.tris[:, 1]], p[self.tris[:, 2]]
        return float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())

    def feature_length(self, included_angle=150.0):
        """Total length of edges whose face normals differ by more than (180 - includedAngle) degrees (surfaceFeatureExtract)."""
        if len(self.tris) == 0:
            return 0.0
        p = self.points
        n = np.cross(p[self.tris[:, 1]] - p[self.tris[:, 0]], p[self.tris[:, 2]] - p[self.tris[:, 0]])
        ln = np.linalg.norm(n, axis=1)
        n = n / np.where(ln > 0, ln, 1)[:, None]
        T = len(self.tris)
        e = np.concatenate([self.tris[:, [0, 1]], self.tris[:, [1, 2]], self.tris[:, [2, 0]]])
        tri = np.tile(np.arange(T), 3)
        e.sort(axis=1)
        key = e[:, 0] * (len(p) + 1) + e[:, 1]
        o = np.argsort(key, kind="stable")
        k, e, tri = key[o], e[o], tri[o]
        same = k[:-1] == k[1:]
        i = np.nonzero(same)[0]
        cosv = np.einsum("ij,ij->i", n[tri[i]], n[tri[i + 1]])
        sharp = cosv < np.cos(np.radians(180.0 - included_angle))
        a, b = p[e[i[sharp], 0]], p[e[i[sharp], 1]]
        return float(np.linalg.norm(a - b, axis=1).sum())

    def signed_volume(self):
        p = self.points
        a, b, c = p[self.tris[:, 0]], p[self.tris[:, 1]], p[self.tris[:, 2]]
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)

    def volume(self):
        p = self.points
        a, b, c = p[self.tris[:, 0]], p[self.tris[:, 1]], p[self.tris[:, 2]]
        return float(abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0)

    def inside(self, pts, axis=0):
        """Ray-parity test (works for closed surfaces). pts: (n,3). Uses a slightly skewed ray."""
        pts = np.atleast_2d(np.asarray(pts, float))
        p = self.points
        A, B, C = p[self.tris[:, 0]], p[self.tris[:, 1]], p[self.tris[:, 2]]
        d = np.array([1.0, 1.234567e-3, 2.345678e-3])
        d /= np.linalg.norm(d)
        e1, e2 = B - A, C - A
        h = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, h)
        good = np.abs(det) > 1e-30
        inv = np.zeros_like(det)
        inv[good] = 1.0 / det[good]
        res = np.zeros(len(pts), bool)
        for i, o in enumerate(pts):
            s = o - A
            u = np.einsum("ij,ij->i", s, h) * inv
            q = np.cross(s, e1)
            v = (q @ d) * inv
            t = np.einsum("ij,ij->i", e2, q) * inv
            hit = good & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0)
            res[i] = bool(hit.sum() % 2)
        return res

    def package(self):
        return {"positions": self.points.astype(np.float32), "indices": self.tris.astype(np.uint32).ravel(),
                "regionIds": self.region_ids}


# ---------------------------------------------------------------------------
# readers
# ---------------------------------------------------------------------------

def read_stl(path):
    data = _read(path)
    name = os.path.basename(path).split(".")[0]
    is_bin = True
    if len(data) >= 84:
        ntri = struct.unpack("<I", data[80:84])[0]
        if 84 + 50 * ntri != len(data):
            is_bin = False
        if data[:5].lower() == b"solid" and not (84 + 50 * ntri == len(data)):
            is_bin = False
    else:
        is_bin = False
    if is_bin:
        dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        arr = np.frombuffer(data, dtype=dt, count=ntri, offset=84)
        verts = arr["v"].reshape(-1, 3).astype(np.float64)
        pts, tris = _merge(verts)
        return Surface(pts, tris, name=name, regions=[name])
    txt = data.decode("latin-1")
    regions = []
    region_ids = []
    allv = []
    for m in re.finditer(r"solid[ \t]*([^\n\r]*)(.*?)endsolid", txt, re.S):
        rname = m.group(1).strip().split()[0] if m.group(1).strip() else f"region{len(regions)}"
        body = m.group(2)
        v = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", body)
        if not v:
            continue
        arr = np.array(v, dtype=np.float64)
        regions.append(rname)
        region_ids.append(np.full(len(arr) // 3, len(regions) - 1, np.int32))
        allv.append(arr[: (len(arr) // 3) * 3])
    if not allv:
        v = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", txt)
        arr = np.array(v, dtype=np.float64).reshape(-1, 3)
        allv = [arr]
        regions = [name]
        region_ids = [np.zeros(len(arr) // 3, np.int32)]
    verts = np.concatenate(allv)
    pts, tris = _merge(verts)
    return Surface(pts, tris, np.concatenate(region_ids), regions, name)


def _merge(verts, tol_rel=1e-9):
    """Merge duplicate vertices of a triangle soup."""
    if len(verts) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    span = float(np.ptp(verts, axis=0).max() or 1.0)
    q = np.round(verts / (span * tol_rel)).astype(np.int64)
    _, idx, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return verts[idx], inv.reshape(-1, 3)


def read_obj(path):
    txt = _read(path).decode("latin-1")
    pts = []
    tris = []
    rid = []
    regions = []
    cur = 0
    for line in txt.splitlines():
        if line.startswith("v "):
            pts.append(line.split()[1:4])
        elif line.startswith(("g ", "o ")):
            nm = line.split(None, 1)[1].strip() if len(line.split()) > 1 else f"group{len(regions)}"
            if nm in regions:
                cur = regions.index(nm)
            else:
                regions.append(nm)
                cur = len(regions) - 1
        elif line.startswith("f "):
            ids = [int(tok.split("/")[0]) for tok in line.split()[1:]]
            ids = [i - 1 if i > 0 else len(pts) + i for i in ids]
            for j in range(1, len(ids) - 1):
                tris.append((ids[0], ids[j], ids[j + 1]))
                rid.append(cur)
    if not regions:
        regions = [os.path.basename(path).split(".")[0]]
    return Surface(np.array(pts, dtype=np.float64), np.array(tris, dtype=np.int64), np.array(rid, np.int32),
                   regions, os.path.basename(path).split(".")[0])


def read_emesh(path):
    """featureEdgeMesh / extendedFeatureEdgeMesh: returns (points, edges)."""
    data = pm._open_bytes(path)
    hdr, body = pm.split_header(data)
    body = pm._strip_comments(body)
    binary = hdr.get("format", "ascii") == "binary"
    n1, p1 = pm._find_count_list(body)
    if binary:
        pts, end = pm._read_list_binary(body, p1, n1, 3, np.float64, 8)
        n2, p2 = pm._find_count_list(body, end)
        edges, _ = pm._read_list_binary(body, p2, n2, 2, np.int64, pm._arch(hdr)[0])
    else:
        pts, end = pm._read_list_ascii(body, p1, n1, 3, np.float64)
        n2, p2 = pm._find_count_list(body, end)
        edges, _ = pm._read_list_ascii(body, p2, n2, 2, np.int64)
    return pts, edges.reshape(-1, 2)


def read_vtk_legacy(path):
    """Minimal VTK legacy reader (POLYDATA / UNSTRUCTURED_GRID surfaces) -> dict."""
    data = _read(path)
    header_end = 0
    lines = data.split(b"\n", 4)
    fmt = lines[2].strip().upper() if len(lines) > 2 else b"ASCII"
    is_bin = fmt == b"BINARY"
    pos = sum(len(x) + 1 for x in lines[:3])
    out = {"points": None, "polys": None, "lines": None, "pointData": {}, "cellData": {}}
    n_pts = n_cells = 0
    mode = None

    def read_ascii_numbers(count, pos, dtype):
        end = _skip_tokens(data, pos, count)
        arr = np.array(data[pos:end].split(), dtype=np.float64).astype(dtype)
        return arr, end

    def read_binary(count, pos, dtype):
        size = np.dtype(dtype).itemsize
        arr = np.frombuffer(data, dtype=np.dtype(dtype).newbyteorder(">"), count=count, offset=pos).astype(dtype)
        p = pos + count * size
        if p < len(data) and data[p:p + 1] == b"\n":
            p += 1
        return arr, p

    rd = read_binary if is_bin else read_ascii_numbers
    while pos < len(data):
        nl = data.find(b"\n", pos)
        if nl < 0:
            nl = len(data)
        line = data[pos:nl].strip()
        pos = nl + 1
        if not line:
            continue
        tok = line.split()
        key = tok[0].upper()
        if key == b"DATASET":
            continue
        if key == b"POINTS":
            n_pts = int(tok[1])
            dt = np.float32 if tok[2].lower() == b"float" else np.float64
            arr, pos = rd(n_pts * 3, pos, dt)
            out["points"] = arr.reshape(-1, 3).astype(np.float64)
        elif key in (b"POLYGONS", b"LINES", b"CELLS", b"TRIANGLE_STRIPS", b"VERTICES"):
            if len(tok) >= 3 and tok[0].upper() in (b"POLYGONS", b"LINES", b"CELLS", b"VERTICES") and pos < len(data) and data[pos:pos + 7] == b"OFFSETS":
                # new (5.x) layout: OFFSETS / CONNECTIVITY
                nl = data.find(b"\n", pos)
                otype = data[pos:nl].split()[1]
                pos = nl + 1
                no = int(tok[1])
                offs, pos = rd(no, pos, np.int64 if b"64" in otype else np.int32)
                while data[pos:pos + 1] in (b"\n", b" "):
                    pos += 1
                nl = data.find(b"\n", pos)
                ctype = data[pos:nl].split()[1]
                pos = nl + 1
                conn, pos = rd(int(tok[2]), pos, np.int64 if b"64" in ctype else np.int32)
                cells = (offs.astype(np.int64), conn.astype(np.int64))
            else:
                n = int(tok[1])
                size = int(tok[2])
                arr, pos = rd(size, pos, np.int32)
                cells = _legacy_cells(arr.astype(np.int64), n)
            if key == b"LINES":
                out["lines"] = cells
            elif key in (b"POLYGONS", b"CELLS", b"TRIANGLE_STRIPS"):
                out["polys"] = cells
            n_cells = len(cells[0]) - 1
        elif key == b"CELL_TYPES":
            n = int(tok[1])
            _, pos = rd(n, pos, np.int32)
        elif key == b"POINT_DATA":
            mode = "pointData"
        elif key == b"CELL_DATA":
            mode = "cellData"
        elif key in (b"SCALARS", b"VECTORS", b"NORMALS"):
            name = tok[1].decode()
            dt = np.float32 if tok[2].lower() == b"float" else np.float64
            ncomp = 3 if key != b"SCALARS" else (int(tok[3]) if len(tok) > 3 else 1)
            if key == b"SCALARS":
                nl = data.find(b"\n", pos)
                if data[pos:nl].strip().upper().startswith(b"LOOKUP_TABLE"):
                    pos = nl + 1
            cnt = (n_pts if mode == "pointData" else n_cells) * ncomp
            arr, pos = rd(cnt, pos, dt)
            out[mode][name] = arr.reshape(-1, ncomp) if ncomp > 1 else arr
        elif key == b"FIELD":
            nf = int(tok[2])
            for _ in range(nf):
                while data[pos:pos + 1] in (b"\n", b" ", b"\r"):
                    pos += 1
                nl = data.find(b"\n", pos)
                ft = data[pos:nl].split()
                pos = nl + 1
                if len(ft) < 4:
                    break
                name, ncomp, ntup = ft[0].decode(), int(ft[1]), int(ft[2])
                dt = np.float32 if ft[3].lower() == b"float" else (np.int32 if ft[3].lower() == b"int" else np.float64)
                arr, pos = rd(ncomp * ntup, pos, dt)
                if mode:
                    out[mode][name] = arr.reshape(-1, ncomp) if ncomp > 1 else arr
        elif key == b"METADATA":
            # skip until blank line
            nl = data.find(b"\n\n", pos)
            pos = len(data) if nl < 0 else nl + 2
    return out


def _skip_tokens(data, pos, count):
    """Position after `count` whitespace separated tokens starting at pos."""
    n = len(data)
    i = pos
    k = 0
    ws = b" \t\r\n"
    while k < count and i < n:
        while i < n and data[i] in ws:
            i += 1
        while i < n and data[i] not in ws:
            i += 1
        k += 1
    return i


def _legacy_cells(arr, n):
    """Legacy connectivity [k, i0..ik-1, k, ...] -> (offsets, conn)."""
    al = arr.tolist()
    sizes = []
    i = 0
    for _ in range(n):
        k = al[i]
        sizes.append(k)
        i += k + 1
    sizes = np.array(sizes, np.int64)
    offs = np.zeros(n + 1, np.int64)
    np.cumsum(sizes, out=offs[1:])
    mask = np.ones(len(arr), bool)
    mask[offs[:-1] + np.arange(n)] = False
    return offs, arr[mask][:offs[-1]]


def read_vtp(path):
    """Minimal VTK XML PolyData reader (ascii / binary base64 / raw appended, no compression or zlib)."""
    data = _read(path)
    root = ET.fromstring(data.split(b"<AppendedData", 1)[0] + (b"</VTKFile>" if b"<AppendedData" in data else b""))
    appended = None
    if b"<AppendedData" in data:
        a = data.index(b"<AppendedData")
        u = data.index(b"_", data.index(b">", a)) + 1
        appended = data[u:]
    compressor = root.get("compressor")
    hdr_t = np.uint64 if root.get("header_type") == "UInt64" else np.uint32
    byte_order = "<" if root.get("byte_order", "LittleEndian") == "LittleEndian" else ">"

    def arr_of(el):
        typ = el.get("type")
        dt = np.dtype({"Float32": "f4", "Float64": "f8", "Int32": "i4", "Int64": "i8", "UInt8": "u1",
                       "UInt32": "u4", "UInt64": "u8", "Int8": "i1"}[typ]).newbyteorder(byte_order)
        fmt = el.get("format", "ascii")
        nc = int(el.get("NumberOfComponents", "1"))
        if fmt == "ascii":
            a = np.array(el.text.split(), dtype=dt)
        elif fmt == "binary":
            raw = base64.b64decode("".join(el.text.split()))
            hs = np.dtype(hdr_t).itemsize
            if compressor:
                nb = int(np.frombuffer(raw[:hs], hdr_t)[0])
                sizes = np.frombuffer(raw[3 * hs:3 * hs + nb * hs], hdr_t)
                p = 3 * hs + nb * hs
                chunks = []
                for s in sizes:
                    chunks.append(zlib.decompress(raw[p:p + int(s)]))
                    p += int(s)
                a = np.frombuffer(b"".join(chunks), dtype=dt)
            else:
                a = np.frombuffer(raw[hs:], dtype=dt)
        else:
            off = int(el.get("offset", "0"))
            hs = np.dtype(hdr_t).itemsize
            nbytes = int(np.frombuffer(appended[off:off + hs], hdr_t)[0])
            a = np.frombuffer(appended[off + hs:off + hs + nbytes], dtype=dt)
        a = a.astype(dt.newbyteorder("="))
        return a.reshape(-1, nc) if nc > 1 else a

    piece = root.find(".//Piece")
    out = {"points": None, "polys": None, "lines": None, "pointData": {}, "cellData": {}}
    pel = piece.find("Points/DataArray")
    out["points"] = arr_of(pel).astype(np.float64).reshape(-1, 3)
    for tag, k in (("Polys", "polys"), ("Lines", "lines"), ("Cells", "polys")):
        el = piece.find(tag)
        if el is not None:
            conn = offs = None
            for da in el.findall("DataArray"):
                if da.get("Name") == "connectivity":
                    conn = arr_of(da).astype(np.int64)
                elif da.get("Name") == "offsets":
                    offs = arr_of(da).astype(np.int64)
            if conn is not None and offs is not None:
                out[k] = (np.concatenate([[0], offs]), conn)
    for tag, k in (("PointData", "pointData"), ("CellData", "cellData")):
        el = piece.find(tag)
        if el is not None:
            for da in el.findall("DataArray"):
                out[k][da.get("Name")] = arr_of(da).astype(np.float64)
    return out


def vtk_to_package(v, field=None, comp=None):
    """Convert a vtk dict into renderable packages (surface and/or lines)."""
    res = {}
    pts = v["points"]
    if pts is None:
        return res

    def scal(arr):
        if arr is None:
            return None
        if arr.ndim == 2:
            if comp in ("x", "y", "z"):
                return arr[:, "xyz".index(comp)]
            return np.linalg.norm(arr, axis=1)
        return arr

    pdata = v["pointData"]
    cdata = v["cellData"]
    fields = sorted(set(pdata) | set(cdata))
    res["fields"] = fields
    if field is None and fields:
        field = next((f for f in fields if f in ("U", "p", "T")), fields[0])
    if v.get("polys") is not None:
        offs, conn = v["polys"]
        sizes = np.diff(offs)
        tris = []
        tcell = []
        for k in np.unique(sizes):
            if k < 3:
                continue
            sel = np.nonzero(sizes == k)[0]
            st = offs[sel]
            for j in range(1, k - 1):
                tris.append(np.stack([conn[st], conn[st + j], conn[st + j + 1]], 1))
                tcell.append(sel)
        if tris:
            tris = np.concatenate(tris)
            tcell = np.concatenate(tcell)
            surf = {"positions": pts.astype(np.float32), "indices": tris.astype(np.uint32).ravel()}
            if field in pdata:
                surf["pointScalars"] = scal(pdata[field]).astype(np.float32)
            elif field in cdata:
                surf["cellScalars"] = scal(cdata[field])[tcell].astype(np.float32)
            res["surface"] = surf
    if v.get("lines") is not None:
        offs, conn = v["lines"]
        sizes = np.diff(offs)
        a = []
        for i in range(len(sizes)):
            seg = conn[offs[i]:offs[i + 1]]
            if len(seg) >= 2:
                a.append(np.stack([seg[:-1], seg[1:]], 1))
        if a:
            pairs = np.concatenate(a)
            ln = {"positions": pts.astype(np.float32), "indices": pairs.astype(np.uint32).ravel()}
            if field in pdata:
                ln["scalars"] = scal(pdata[field]).astype(np.float32)
            res["lines"] = ln
    res["field"] = field
    return res


def read_any(path):
    low = path.lower()
    if low.endswith(".gz"):
        low = low[:-3]
    if low.endswith(".stl") or low.endswith(".stla") or low.endswith(".stlb"):
        return read_stl(path)
    if low.endswith(".obj"):
        return read_obj(path)
    if low.endswith(".vtk"):
        v = read_vtk_legacy(path)
        return _vtk_surface(v, path)
    if low.endswith(".vtp"):
        return _vtk_surface(read_vtp(path), path)
    raise ValueError(f"Desteklenmeyen yüzey formatı: {os.path.basename(path)}")


def _vtk_surface(v, path):
    pkg = vtk_to_package(v)
    s = pkg.get("surface")
    if not s:
        raise ValueError("VTK dosyasında yüzey yok")
    tris = s["indices"].reshape(-1, 3).astype(np.int64)
    return Surface(v["points"], tris, name=os.path.basename(path).split(".")[0])


SURFACE_EXT = (".stl", ".stla", ".stlb", ".obj", ".vtk", ".vtp", ".stl.gz", ".obj.gz", ".ftr", ".ac", ".nas", ".off", ".smesh", ".tri")


def suggest_location(bounds_min, bounds_max, surfaces, mode="external", n_try=400, seed=1):
    """Find a point inside the background box which is outside (external) or inside (internal) the surfaces."""
    rng = np.random.default_rng(seed)
    mn = np.asarray(bounds_min, float)
    mx = np.asarray(bounds_max, float)
    span = mx - mn
    cand = mn + span * (0.05 + 0.9 * rng.random((n_try, 3)))
    # irrational offset to avoid sitting on cell faces
    cand += span * 1.234567e-4
    if not surfaces:
        return (mn + mx) / 2 + span * 1.234567e-4
    ntri = sum(len(s.tris) for s in surfaces)
    cand = cand[: (120 if ntri > 200000 else n_try)]
    ins = np.zeros(len(cand), bool)
    for s in surfaces:
        if len(s.tris):
            ins |= s.inside(cand)
    if mode == "internal":
        ok = cand[ins]
    else:
        ok = cand[~ins]
    if len(ok) == 0:
        return None
    # prefer a point far from the surfaces (true point-triangle distance: long CAD triangles have no
    # vertices near their middle, so a vertex-distance criterion would pick points next to a wall)
    A = np.concatenate([s.points[s.tris[:, 0]] for s in surfaces if len(s.tris)])
    B = np.concatenate([s.points[s.tris[:, 1]] for s in surfaces if len(s.tris)])
    C = np.concatenate([s.points[s.tris[:, 2]] for s in surfaces if len(s.tris)])
    if len(A) > 400000:
        sel = rng.choice(len(A), 400000, replace=False)
        A, B, C = A[sel], B[sel], C[sel]
    best = None
    bestd = -1
    for c in ok[:(25 if len(A) > 100000 else 60)]:
        dd = point_triangles_distance(c, A, B, C)
        if dd > bestd:
            bestd = dd
            best = c
    return best


def _tri_arrays(surfaces, cap=None, seed=1):
    A = [s.points[s.tris[:, 0]] for s in surfaces if len(s.tris)]
    if not A:
        z = np.zeros((0, 3))
        return z, z, z
    A = np.concatenate(A)
    B = np.concatenate([s.points[s.tris[:, 1]] for s in surfaces if len(s.tris)])
    C = np.concatenate([s.points[s.tris[:, 2]] for s in surfaces if len(s.tris)])
    if cap and len(A) > cap:
        sel = np.random.default_rng(seed).choice(len(A), cap, replace=False)
        A, B, C = A[sel], B[sel], C[sel]
    return A, B, C


def ray_hits(o, d, surfaces):
    """Sorted distances t > 0 at which the ray o + t·d crosses a triangle of the surfaces."""
    o = np.asarray(o, float)
    d = np.asarray(d, float)
    out = []
    for s in surfaces:
        if not len(s.tris):
            continue
        p = s.points
        A, B, C = p[s.tris[:, 0]], p[s.tris[:, 1]], p[s.tris[:, 2]]
        e1, e2 = B - A, C - A
        hv = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, hv)
        good = np.abs(det) > 1e-300
        inv = np.zeros_like(det)
        inv[good] = 1.0 / det[good]
        sv = o - A
        u = np.einsum("ij,ij->i", sv, hv) * inv
        q = np.cross(sv, e1)
        v = (q @ d) * inv
        t = np.einsum("ij,ij->i", e2, q) * inv
        hit = good & (u >= -1e-12) & (v >= -1e-12) & (u + v <= 1 + 1e-12) & (t > 0)
        out.append(t[hit])
    return np.sort(np.concatenate(out)) if out else np.zeros(0)


def inside_any(surfaces, p):
    """Names of the (closed) surfaces that contain point p."""
    return [s.name or "surface" for s in surfaces if len(s.tris) and bool(s.inside([p])[0])]


def _in_box(p, box, rel=0.0):
    if box is None:
        return None
    mn, mx = np.asarray(box[0], float), np.asarray(box[1], float)
    pad = (mx - mn) * rel
    return bool(np.all(p > mn + pad) and np.all(p < mx - pad))


def location_from_pick(surfaces, point, direction, mode="external", box=None):
    """locationInMesh from a point the user clicked on a surface.

    direction is the viewing ray (camera → point). For internal flow the point is placed by walking *into*
    the clicked wall along the ray and taking the middle of the first gap that lies inside the geometry
    (e.g. a pipe's centre line); for external flow by walking back towards the camera (and, if needed, out
    through the far side) and taking the middle of the first gap outside every closed surface and inside the
    background box. Returns (point, gap length) or (None, 0)."""
    p = np.asarray(point, float)
    d = np.asarray(direction, float)
    d = d / (np.linalg.norm(d) or 1.0)
    pts = np.concatenate([s.points for s in surfaces if len(s.points)]) if surfaces else p[None]
    L = float(np.linalg.norm(pts.max(0) - pts.min(0))) or 1.0
    if box is not None:
        L = max(L, float(np.linalg.norm(np.asarray(box[1], float) - np.asarray(box[0], float))))
    eps = 1e-7 * L
    want_inside = mode == "internal"

    def box_exit(dd):
        if box is None:
            return 1.5 * L
        mn, mx = np.asarray(box[0], float), np.asarray(box[1], float)
        t = np.inf
        for i in range(3):
            if dd[i] > 1e-15:
                t = min(t, (mx[i] - p[i]) / dd[i])
            elif dd[i] < -1e-15:
                t = min(t, (mn[i] - p[i]) / dd[i])
        return max(float(t), 0.0) if np.isfinite(t) else 1.5 * L

    cands = []
    for dd in ((d, -d) if want_inside else (-d, d)):
        tb = box_exit(dd)
        ts = ray_hits(p, dd, surfaces)
        ts = [float(t) for t in ts if 20 * eps < t < tb]
        stops = [0.0] + ts + [tb]
        for a, b in zip(stops[:-1], stops[1:]):
            if b - a > 40 * eps:
                # off-centre on purpose: an exact middle can coincide with a background cell face
                cands.append((p + dd * (a + 0.4873 * (b - a)), b - a))
    for c, gap in cands:
        if box is not None and not _in_box(c, box):
            continue
        if bool(inside_any(surfaces, c)) == want_inside:
            return c, gap
    return None, 0.0


def location_check(surfaces, p, box=None, cells=None, skip_z=None):
    """Where is locationInMesh? inside which closed surfaces, inside the background box, how far from the
    nearest wall and whether it sits on a background-mesh cell face (cells: (mn, mx, n) uniform block).
    skip_z = (z0, z1): a 2D slice (mesh2d) whose background box lies on top of it: the surfaces are checked at the
    point's projection onto the slice's middle plane, without the triangles in the planes z0 / z1 (its back / front)."""
    p = np.asarray(p, float)
    ps = p if skip_z is None else np.array([p[0], p[1], 0.5 * (skip_z[0] + skip_z[1])])
    res = {"inside": inside_any(surfaces, ps), "inBox": _in_box(p, box), "dist": None, "onFace": False}
    A, B, C = _tri_arrays(surfaces, cap=400000)
    if len(A) and skip_z is not None:
        z0, z1 = skip_z
        tol = 1e-6 * max(abs(z1 - z0), 1e-300)
        Z = np.stack([A[:, 2], B[:, 2], C[:, 2]], 1)
        cap = np.all(np.abs(Z - z0) <= tol, 1) | np.all(np.abs(Z - z1) <= tol, 1)
        A, B, C = A[~cap], B[~cap], C[~cap]
    if len(A):
        res["dist"] = point_triangles_distance(ps, A, B, C)
    if cells is not None:
        mn, mx, n = (np.asarray(x, float) for x in cells)
        h = (mx - mn) / np.maximum(n, 1)
        f = (p - mn) / np.where(h > 0, h, 1.0)
        res["h0"] = float(h.max())
        res["onFace"] = bool(np.any(np.abs(f - np.round(f)) < 1e-3))
    return res


def point_triangles_distance(p, A, B, C):
    """Smallest Euclidean distance from point p to the triangles (A[i], B[i], C[i])."""
    p = np.asarray(p, float)
    AB, AC = B - A, C - A
    N = np.cross(AB, AC)
    nn = np.einsum("ij,ij->i", N, N)
    good = nn > 1e-300
    AP = p - A
    t = np.einsum("ij,ij->i", AP, N) / np.where(good, nn, 1.0)
    v2 = AP - N * t[:, None]
    d00 = np.einsum("ij,ij->i", AB, AB)
    d01 = np.einsum("ij,ij->i", AB, AC)
    d11 = np.einsum("ij,ij->i", AC, AC)
    d20 = np.einsum("ij,ij->i", v2, AB)
    d21 = np.einsum("ij,ij->i", v2, AC)
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) > 1e-300, den, 1.0)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    inside = good & (v >= 0) & (w >= 0) & (v + w <= 1)
    dplane = np.abs(t) * np.sqrt(nn)

    def seg(P0, P1):
        d = P1 - P0
        L = np.einsum("ij,ij->i", d, d)
        s = np.clip(np.einsum("ij,ij->i", p - P0, d) / np.where(L > 0, L, 1.0), 0.0, 1.0)
        X = P0 + d * s[:, None]
        return np.sqrt(np.einsum("ij,ij->i", p - X, p - X))

    de = np.minimum(np.minimum(seg(A, B), seg(B, C)), seg(C, A))
    return float(np.where(inside, dplane, de).min()) if len(A) else 0.0
