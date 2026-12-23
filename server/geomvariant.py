"""Geometry of a parametric study variant made from a CAD package (study parameter kind 'cad').

The browser evaluates the CAD model once per combination of CAD parameter values and builds the same package as
*Mesh'e gönder* (main STL, zone body STLs, 2D slice); study.put_geometry() stores it under <study>/geom/<gid>/ with
store(). When the variant case is created, apply() puts it into the copy of the base case:

  - surfaces, zone record and zone dictionaries through cadzones.apply_package (same code path as a CAD export);
  - 2D: the slice set-up is redone with the base case's background cell size (mesh2d.setup(h0=…));
    3D: the background box follows the new surface (fit_background: per-axis linear map from the base surface's
    bounding box to the new one, cell size kept), and so do the box-shaped geometries of snappyHexMeshDict;
  - locationInMesh is found again for the new geometry (locate.suggest) with the base case's flow type.
"""
from __future__ import annotations

import json
import os
import re
import shutil

import numpy as np

import cadzones as CZ
import foamdict as fd
import locate as LOC
import mesh2d as M2
import meshdiag as MD
import surfaces as SF
import templates as T

PKG = "package.json"
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_VEC_RE = re.compile(r"\(\s*(" + _NUM + r")\s+(" + _NUM + r")\s+(" + _NUM + r")\s*\)")
_HEX_RE = re.compile(r"\bhex\s*\(([^()]*)\)\s*(?:\"[^\"]*\"\s*|[A-Za-z_][\w.:-]*\s*)?\(([^()]*)\)")
BOX_TYPES = ("searchableBox", "box")


class GeomError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------------
# stored packages
def store(gdir, pkg):
    """Write a checked package (cadzones.check_package) to gdir: the STLs and package.json (without the STL texts)."""
    if os.path.isdir(gdir):
        shutil.rmtree(gdir)
    os.makedirs(gdir)
    files = [(pkg["file"], pkg["stl"])] + [(z["file"], z["stl"]) for z in pkg["zones"]]
    for name, text in files:
        with open(os.path.join(gdir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    meta = {"file": pkg["file"], "twoD": pkg["twoD"], "model": pkg.get("model"),
            "zones": [{k: v for k, v in z.items() if k != "stl"} for z in pkg["zones"]]}
    with open(os.path.join(gdir, PKG), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


def read_package(gdir):
    """The package stored by store(), STL texts read back (validated again by cadzones.apply_package)."""
    p = os.path.join(gdir, PKG)
    if not os.path.isfile(p):
        raise GeomError(f"Geometri paketi yok: {gdir}")
    with open(p, encoding="utf-8") as f:
        meta = json.load(f)

    def text(name):
        if not isinstance(name, str) or not M2.NAME.fullmatch(name):
            raise GeomError(f"Geometri paketinde geçersiz dosya adı: {name}")
        fp = os.path.join(gdir, name)
        if not os.path.isfile(fp):
            raise GeomError(f"Geometri paketinde {name} yok")
        with open(fp, encoding="utf-8") as f:
            return f.read()
    zones = []
    for z in meta.get("zones") or []:
        z = dict(z)
        z["stl"] = text(z.get("file"))
        zones.append(z)
    return {"file": meta.get("file"), "stl": text(meta.get("file")), "twoD": meta.get("twoD"), "zones": zones,
            "model": meta.get("model")}


def region_names(path):
    """Solid (patch) names of an STL file."""
    return sorted({r["name"] for r in SF.read_any(path).info()["regions"]})


# ---------------------------------------------------------------------------------------------------------------------
# background box
def _mapper(old_bb, new_bb):
    """Per-axis linear map that takes old_bb onto new_bb (an axis of zero old extent is only shifted)."""
    omn, omx = np.asarray(old_bb[0], float), np.asarray(old_bb[1], float)
    nmn, nmx = np.asarray(new_bb[0], float), np.asarray(new_bb[1], float)
    ospan, nspan = omx - omn, nmx - nmn
    tiny = 1e-12 * max(float(ospan.max()), float(nspan.max()), 1e-300)
    s = np.where(ospan > tiny, nspan / np.where(ospan > tiny, ospan, 1.0), 1.0)
    return lambda p: nmn + (np.asarray(p, float) - omn) * s


def _fmt_vec(v):
    return "(" + " ".join(T.fmt(float(f"{x:.12g}")) for x in v) + ")"


def _strip_comments(s):
    s = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), s, flags=re.S)
    return re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), s)


def _entry_span(doc, key):
    node, _, entry = doc.resolve([key])
    if node is None or entry is None or entry.value is None:
        raise GeomError(f"blockMeshDict içinde '{key}' bulunamadı")
    return entry.value.start, entry.value.end


def _count(doc, tok):
    if re.fullmatch(r"\d+", tok):
        return int(tok)
    m = re.fullmatch(r"\$\{?([A-Za-z_]\w*)\}?", tok)
    txt = doc.get_text([m.group(1)]) if m else None
    if txt is None or not re.fullmatch(r"\s*\d+\s*", txt):
        raise GeomError(f"Arka plan hücre sayısı '{tok}' okunamadı (yalnızca tam sayı ya da $değişken)")
    return int(txt)


def _parse_background(case):
    """Validate and parse a single-block axis-aligned literal-vertex blockMeshDict."""
    rel = next((r for r in ("system/blockMeshDict", "constant/polyMesh/blockMeshDict") if os.path.isfile(os.path.join(case, r))), None)
    if not rel:
        raise GeomError("blockMeshDict yok: arka plan kutusu uydurulamıyor")
    doc = fd.load(os.path.join(case, rel))
    j = doc.to_json()
    sc = T.fnum(j.get("scale", j.get("convertToMeters", "1")), 1) or 1.0
    # vertices: every entry must be a literal (x y z)
    a, b = _entry_span(doc, "vertices")
    seg = _strip_comments(doc.text[a:b])
    hits = list(_VEC_RE.finditer(seg))
    rest = _VEC_RE.sub("", seg)
    if not hits or not re.fullmatch(r"\s*\(\s*\)\s*", rest):
        raise GeomError("blockMeshDict köşeleri sayı değil (değişken / #calc): arka plan kutusu uydurulamıyor")
    old = np.array([[float(x) for x in m.groups()] for m in hits]) * sc
    # the block: one axis-aligned hex
    ba, bb = _entry_span(doc, "blocks")
    bseg = _strip_comments(doc.text[ba:bb])
    hx = list(_HEX_RE.finditer(bseg))
    if len(hx) != 1 or len(re.findall(r"\bhex\b", bseg)) != 1:
        raise GeomError("Arka plan blockMeshDict'i tek hex blok olmalı")
    idx = [int(x) for x in hx[0].group(1).split()]
    toks = hx[0].group(2).split()
    if len(idx) != 8 or len(toks) != 3 or max(idx) >= len(old):
        raise GeomError("blockMeshDict bloğu okunamadı")
    counts = [_count(doc, t) for t in toks]
    axes = []
    for k, (i, jj) in enumerate(((0, 1), (0, 3), (0, 4))):
        d_old = old[idx[jj]] - old[idx[i]]
        ax = int(np.argmax(np.abs(d_old)))
        if np.abs(np.delete(d_old, ax)).max() > 1e-9 * abs(d_old[ax]) or abs(d_old[ax]) == 0:
            raise GeomError("Arka plan kutusu eksenlere hizalı değil: uydurulamıyor")
        axes.append((i, jj, ax, abs(d_old[ax]) / counts[k]))
    return doc, sc, old, ba, hx[0], idx, counts, axes


def check_background(case):
    """Raise GeomError if the case's blockMeshDict cannot be fitted by fit_background()."""
    _parse_background(case)


def fit_background(case, old_bb, new_bb):
    """Move the single-block background box (blockMeshDict) and the box geometries of snappyHexMeshDict with the map
    old_bb → new_bb of the main surface's bounding box; the cell size of every block direction is kept, the counts
    become max(1, round(span / h)). Returns notes."""
    f = _mapper(old_bb, new_bb)
    notes = []
    doc, sc, old, ba, hx0, idx, counts, axes = _parse_background(case)
    new = np.array([f(v) for v in old])
    newc = [max(1, int(round(abs(new[idx[jj]][ax] - new[idx[i]][ax]) / h))) for i, jj, ax, h in axes]
    # write: the block counts first (later in the file), then the vertices
    s0, s1 = hx0.span(2)
    doc.replace_span(ba + s0, ba + s1, " ".join(str(n) for n in newc))
    a, b = _entry_span(doc, "vertices")
    raw = doc.text[a:b]
    seg = _strip_comments(raw)
    out, last = [], 0
    for m, v in zip(_VEC_RE.finditer(seg), new):
        out.append(raw[last:m.start()])
        out.append(_fmt_vec(v / sc))
        last = m.end()
    out.append(raw[last:])
    doc.replace_span(a, b, "".join(out))
    fd.save(doc)
    c0, c1 = int(np.prod(counts)), int(np.prod(newc))
    notes.append(f"Arka plan kutusu yeni yüzeye uyduruldu: {'×'.join(map(str, counts))} → {'×'.join(map(str, newc))} hücre "
                 f"({c0} → {c1})")
    notes += fit_boxes(case, f)
    return notes


def fit_boxes(case, f):
    """Box geometries of snappyHexMeshDict (wake box, box refinement regions) moved with the map f."""
    p = os.path.join(case, "system", "snappyHexMeshDict")
    if not os.path.isfile(p):
        return []
    doc = fd.load(p)
    moved = []
    for key in doc.entry_keys(["geometry"]):
        if (doc.get_text(["geometry", key, "type"]) or "").strip() not in BOX_TYPES:
            continue
        mn, mx = doc.get_text(["geometry", key, "min"]), doc.get_text(["geometry", key, "max"])
        if mn is None or mx is None:
            continue
        a, b = f(T.parse_vec(mn)), f(T.parse_vec(mx))
        doc.set(["geometry", key, "min"], _fmt_vec(np.minimum(a, b)))
        doc.set(["geometry", key, "max"], _fmt_vec(np.maximum(a, b)))
        moved.append(key)
    if moved:
        fd.save(doc)
        return [f"snappy kutuları geometriyle taşındı: {', '.join(moved)}"]
    return []


# ---------------------------------------------------------------------------------------------------------------------
def flow_mode(case):
    """'internal' / 'external': the case's mesh intent, else whether its locationInMesh lies inside the surfaces."""
    mode = MD.get_intent(case)
    if mode:
        return mode
    try:
        cur = fd.load(os.path.join(case, "system", "snappyHexMeshDict")).get_text(["castellatedMeshControls", "locationInMesh"])
        if cur is not None and SF.inside_any(LOC.snappy_surfaces(case), T.parse_vec(cur)):
            return "internal"
    except Exception:  # noqa: BLE001 — unreadable dictionary / surface: assume the common case
        pass
    return "external"


def apply(dst, base, gdir):
    """Put the stored geometry package into the variant case dst (a copy of base). Returns notes; GeomError when the
    variant cannot be meshed (the study goes on with the other variants)."""
    pkg = read_package(gdir)
    tri = os.path.join(dst, "constant", "triSurface", pkg["file"])
    if not os.path.isfile(tri):
        raise GeomError(f"Taban vakada constant/triSurface/{pkg['file']} yok")
    old_bb = SF.read_any(tri).bounds()
    mode = flow_mode(dst)
    rec0 = M2.get_record(base)
    try:
        r = CZ.apply_package(dst, pkg)
    except ValueError as e:
        raise GeomError(str(e))
    notes = list(r.get("notes") or [])
    new_bb = SF.read_any(tri).bounds()
    if pkg.get("twoD"):
        try:
            s = M2.setup(dst, h0=(rec0 or {}).get("h0"))
        except M2.Mesh2DError as e:
            raise GeomError(f"mesh kurulamadı: {e}")
        if CZ.load(dst):
            notes += CZ.write_dicts(dst)        # zone dictionaries name the copies the set-up just wrote
        notes.append(f"2B arka plan kutusu: {'×'.join(map(str, s['cells']))} hücre (h = {T.fmt(s['h0'])})")
        notes += fit_boxes(dst, _mapper(old_bb, new_bb))
    else:
        notes += fit_background(dst, old_bb, new_bb)
    try:
        loc = LOC.suggest(dst, mode)["location"]
    except LOC.LocateError as e:
        raise GeomError(f"mesh kurulamadı: {e}")
    sp = os.path.join(dst, "system", "snappyHexMeshDict")
    doc = fd.load(sp)
    doc.set(["castellatedMeshControls", "locationInMesh"], _fmt_vec(loc))
    fd.save(doc)
    return notes
