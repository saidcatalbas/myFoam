"""Zone bodies from CAD: refinement / MRF / porous regions sent with the CAD surface as separate closed STLs.

The CAD export (POST /api/cad/export with 'zones') writes the main surface and one STL per zone body into
constant/triSurface, keeps the list in .myfoam/cadzones.json (SI) and writes the zone dictionaries:

  - snappyHexMeshDict (when it exists): each zone STL in 'geometry' (in 2D its stretched copy <name>_2d.stl) and,
    for level > 0, a 'refinementRegions' entry (mode inside). Never a refinement surface: no wall, no baffle.
  - system/topoSetDict.cadZones: searchableSurfaceToCell → cellSet → setToCellZone for MRF and porous zones (run as
    'topoSet -dict system/topoSetDict.cadZones' after the mesh, or after extrudeMesh in 2D).
  - constant/MRFProperties: MRF_<name>; fvOptions (system/ or constant/, whichever the case has): porosity_<name>
    (explicitPorositySource, DarcyForchheimer, same layout as the Zones panel writes).

The record keeps the names of the entries it wrote ('generated'): the next write removes those no longer produced
(a zone renamed, its role removed or changed) and never touches entries written by hand.
"""
from __future__ import annotations

import json
import math
import os
import re

import cases as CS
import foamdict as fd
import mesh2d as M2
import polymesh as pm
import surfaces as SF

REC = "cadzones.json"
KINDS = ("refine", "mrf", "porous")
CELLZONE_KINDS = ("mrf", "porous")
ZNAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")          # what the CAD's word() makes (file name and cellZone)
PATCH = re.compile(r"[A-Za-z_][\w.\-]{0,127}")
GEN_KEY = re.compile(r"[\w.\-]{1,140}")
FV_FILES = ("system/fvOptions", "constant/fvOptions")
TOPO = "system/topoSetDict.cadZones"
MRF_FILE = "constant/MRFProperties"
SNAPPY = "system/snappyHexMeshDict"
MAX_ZONES = 64
NU_DEFAULT = 1.5e-5


# ---------------------------------------------------------------------------------------------------------------------
# validation
def _num(v, what, lo=None, hi=None, pos=False):
    if isinstance(v, bool):
        raise ValueError(f"{what} sayı olmalı")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{what} sayı olmalı")
    if not math.isfinite(x):
        raise ValueError(f"{what} sonlu bir sayı olmalı")
    if pos and x <= 0:
        raise ValueError(f"{what} pozitif olmalı")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ValueError(f"{what} {lo} … {hi} aralığında olmalı")
    return x


def _vec(v, what, unit=False):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"{what} üç bileşenli olmalı")
    x = [_num(a, what) for a in v]
    n = math.sqrt(sum(a * a for a in x))
    if unit:
        if n <= 1e-12:
            raise ValueError(f"{what} sıfır olamaz")
        x = [a / n for a in x]
    return x


def _patches(v, what):
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > 1000:
        raise ValueError(f"{what} ad listesi olmalı")
    out = []
    for p in v:
        if not isinstance(p, str) or not PATCH.fullmatch(p):
            raise ValueError(f"{what}: geçersiz yama adı {str(p)[:40]!r}")
        if p not in out:
            out.append(p)
    return out


def _zone(z, need_stl=True):
    """One zone of a package (need_stl) or of the stored record → normalized dict; ValueError otherwise."""
    if not isinstance(z, dict):
        raise ValueError("Bölge {ad, tür, …} olmalı")
    name = z.get("name")
    if not isinstance(name, str) or not ZNAME.fullmatch(name):
        raise ValueError(f"Geçersiz bölge adı: {str(name)[:40]!r} (harfle başlayan harf / rakam / _)")
    kind = z.get("kind")
    if kind not in KINDS:
        raise ValueError(f"{name}: bilinmeyen bölge türü {str(kind)[:20]!r}")
    lv = _num(z.get("level", 0), f"{name}: seviye", 0, 10)
    if lv != int(lv):
        raise ValueError(f"{name}: seviye tam sayı olmalı")
    out = {"name": name, "file": name + ".stl", "kind": kind, "level": int(lv)}
    if not M2.NAME.fullmatch(out["file"]):
        raise ValueError(f"{name}: geçersiz dosya adı")
    if need_stl:
        stl = z.get("stl")
        if not isinstance(stl, str) or not stl.lstrip().startswith("solid"):
            raise ValueError(f"{name}: STL verisi yok")
        out["stl"] = stl
    if kind == "mrf":
        m = z.get("mrf")
        if not isinstance(m, dict):
            raise ValueError(f"{name}: MRF verisi yok")
        out["mrf"] = {"omega": _num(m.get("omega"), f"{name}: ω"), "axis": _vec(m.get("axis"), f"{name}: eksen", unit=True),
                      "origin": _vec(m.get("origin"), f"{name}: merkez"),
                      "nonRotating": _patches(m.get("nonRotating"), f"{name}: duran yamalar"),
                      "rotating": _patches(m.get("rotating"), f"{name}: dönen yamalar")}
    elif kind == "porous":
        p = z.get("porous")
        if not isinstance(p, dict):
            raise ValueError(f"{name}: gözenekli bölge verisi yok")
        model = p.get("model")
        if model not in ("inertial", "viscous"):
            raise ValueError(f"{name}: model inertial ya da viscous olmalı")
        out["porous"] = {"dp": _num(p.get("dp"), f"{name}: Δp", lo=0), "U": _num(p.get("U"), f"{name}: U", pos=True),
                         "L": _num(p.get("L"), f"{name}: L", pos=True), "model": model,
                         "aniso": _num(p.get("aniso"), f"{name}: dik yön katı", lo=0), "rho": _num(p.get("rho"), f"{name}: ρ", pos=True),
                         "e1": _vec(p.get("e1"), f"{name}: e1", unit=True), "e3": _vec(p.get("e3"), f"{name}: e3", unit=True)}
    return out


def check_package(pkg):
    """Validated CAD export package {file, stl, twoD, zones, model}: names are OpenFOAM words / plain file names,
    numbers finite, kinds known, levels integers 0…10. Raises ValueError with a Turkish message."""
    if not isinstance(pkg, dict):
        raise ValueError("Paket bir sözlük olmalı")
    file = pkg.get("file")
    if not isinstance(file, str) or not M2.NAME.fullmatch(file):
        raise ValueError("Geçersiz yüzey dosyası adı")
    stl = pkg.get("stl")
    if not isinstance(stl, str) or not stl.lstrip().startswith("solid"):
        raise ValueError("STL verisi yok")
    two = pkg.get("twoD")
    if two is not None:      # 2D model: z range of the slice (SI)
        if not isinstance(two, dict):
            raise ValueError("twoD {z0, z1} olmalı")
        try:
            z0, z1 = float(two.get("z0")), float(two.get("z1"))
        except (TypeError, ValueError):
            raise ValueError("twoD: z0 / z1 sayı olmalı")
        if not (math.isfinite(z0) and math.isfinite(z1)) or z0 >= z1:
            raise ValueError("twoD: z0 < z1 olmalı")
        two = {"z0": z0, "z1": z1}
    zs = pkg.get("zones") or []
    if not isinstance(zs, list) or len(zs) > MAX_ZONES:
        raise ValueError(f"Bölge listesi en fazla {MAX_ZONES} öğe olmalı")
    zones = [_zone(z) for z in zs]
    taken = {file.lower(), M2.side_name(file).lower()}
    for z in zones:
        for f in (z["file"], M2.side_name(z["file"])):
            if f.lower() in taken:
                raise ValueError(f"Bölge dosya adı çakışıyor: {f}")
            taken.add(f.lower())
    model = pkg.get("model")
    return {"file": file, "stl": stl, "twoD": two, "zones": zones, "model": model if isinstance(model, str) else None}


# ---------------------------------------------------------------------------------------------------------------------
# porous coefficients (same formula as the Zones panel)
def porous_coeffs(dp, U, L, model, aniso, rho, nu):
    """Darcy-Forchheimer d [1/m²] and f [1/m] in the porous coordinate system (flow direction first; the two
    perpendicular directions × aniso). Incompressible solvers use kinematic p: S = −(ν d + ½|U| f) U, so
    Δp / (ρ L) = ν d U + ½ f U²: inertial → f = 2·Δp/(ρ L U²), viscous → d = Δp/(ρ L ν U)."""
    rho = float(rho) or 1.2
    nu = float(nu) or NU_DEFAULT
    dpl = float(dp or 0) / max(float(L or 1), 1e-12)
    u = max(float(U or 1), 1e-12)
    dk = dpl / rho
    d = f = 0.0
    if model == "inertial":
        f = 2 * dk / (u * u)
    else:
        d = dk / (nu * u)
    a = float(aniso) if aniso is not None else 1.0
    return {"d": [d, d * a, d * a], "f": [f, f * a, f * a]}


# ---------------------------------------------------------------------------------------------------------------------
# the record
def _rec_path(case):
    return os.path.join(case, ".myfoam", REC)


def load(case):
    """{model, file, zones: [...], generated: {geometry, regions, mrf, fvoptions, fvfile}} or None. The record is a case
    file (possibly edited or downloaded): invalid zones and names are dropped."""
    try:
        with open(_rec_path(case), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    zones = []
    for z in d.get("zones") or []:
        try:
            zones.append(_zone(z, need_stl=False))
        except ValueError:
            pass
    g = d.get("generated") if isinstance(d.get("generated"), dict) else {}
    keys = lambda k: [x for x in (g.get(k) or []) if isinstance(x, str) and GEN_KEY.fullmatch(x)]  # noqa: E731
    gen = {k: keys(k) for k in ("geometry", "regions", "mrf", "fvoptions")}
    gen["fvfile"] = g.get("fvfile") if g.get("fvfile") in FV_FILES else None
    file = d.get("file") if isinstance(d.get("file"), str) and M2.NAME.fullmatch(d.get("file")) else None
    return {"model": d.get("model") if isinstance(d.get("model"), str) else None, "file": file, "zones": zones, "generated": gen}


def _save(case, rec):
    os.makedirs(os.path.join(case, ".myfoam"), exist_ok=True)
    keep = {"model": rec.get("model"), "file": rec.get("file"),
            "zones": [{k: v for k, v in z.items() if k != "stl"} for z in rec["zones"]], "generated": rec.get("generated") or {}}
    with open(_rec_path(case), "w", encoding="utf-8") as f:
        json.dump(keep, f, indent=1)


def _drop_record(case):
    try:
        os.remove(_rec_path(case))
    except OSError:
        pass


def _drop_file(case, file):
    rel = "constant/triSurface/" + file
    p = CS.safe_join(case, rel)
    if os.path.isfile(p):
        CS.backup(case, rel)
        os.remove(p)


def _write_tri(case, file, text):
    rel = "constant/triSurface/" + file
    p = CS.safe_join(case, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        CS.backup(case, rel)
    with open(p, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(text)
    return rel


def side_copies(case, rec=None):
    """2D: snappyHexMesh meshes a box on top of the slice, so each zone STL (cut to the slice z0 … z1, closed) gets a
    copy stretched to the record's zr (<name>_2d.stl, caps kept: 'mode inside' needs a closed surface). Without a set-up
    2D record the copies are stale and go."""
    rec = rec if rec is not None else load(case)
    if not rec:
        return []
    two = M2.get_record(case)
    zr = two.get("zr") if two else None
    out = []
    for z in rec["zones"]:
        side = M2.side_name(z["file"])
        src_p = CS.safe_join(case, "constant/triSurface/" + z["file"])
        if not zr or not os.path.isfile(src_p):
            _drop_file(case, side)
            continue
        z0, z1 = two["z0"], two["z1"]
        s = SF.read_any(src_p)
        P = s.points.astype(float).copy()
        P[:, 2] = zr[0] + (P[:, 2] - z0) * (zr[1] - zr[0]) / (z1 - z0)
        lines = [f"solid {z['name']}"]
        for t in s.tris:
            a, b, c = P[t[0]], P[t[1]], P[t[2]]
            n = [(b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
                 (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
                 (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])]
            ln = math.sqrt(sum(x * x for x in n)) or 1.0
            lines.append("  facet normal %.6g %.6g %.6g\n    outer loop" % (n[0] / ln, n[1] / ln, n[2] / ln))
            for v in (a, b, c):
                lines.append("      vertex %.10g %.10g %.10g" % (v[0], v[1], v[2]))
            lines.append("    endloop\n  endfacet")
        lines.append(f"endsolid {z['name']}")
        _write_tri(case, side, "\n".join(lines) + "\n")
        out.append(side)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# dictionaries
def _vec_text(v, fmt="%.8g"):
    return "(" + " ".join(fmt % x for x in v) + ")"


def _case_nu(case, rho):
    """Kinematic viscosity of the case (transportProperties / physicalProperties nu, or thermophysical μ / ρ) or None."""
    import study as STU   # lazy: study is a large module and may import this one
    try:
        e = STU.viscosity_entry(case)
    except Exception:  # noqa: BLE001
        e = None
    if not e:
        return None
    m = STU.NUM_RE.search(e[2].split("]")[-1])
    if not m:
        return None
    x = float(m.group(0))
    if e[1] and e[1][-1] == "mu":
        x = x / rho
    return x if math.isfinite(x) and x > 0 else None


def _edit(case, rel, fn, obj=None, create=None):
    """Load rel, apply fn(doc), save with a backup if the text changed. create: content for a missing file (or None to
    skip a missing file)."""
    p = os.path.join(case, rel)
    if not os.path.isfile(p):
        if create is None:
            return False
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd.write_text(p, fd.new_file_text(obj, create, location=os.path.dirname(rel)))
        return True
    doc = fd.load(p)
    before = doc.text
    fn(doc)
    if doc.text != before:
        CS.backup(case, rel)
        fd.save(doc)
        return True
    return False


def _drop_entries(doc, base, names, keep):
    for k in names:
        if k not in keep and doc.get(base + [k]) is not None:
            doc.delete(base + [k])


def write_dicts(case):
    """Bring the zone dictionaries in line with the record (see the module docstring) → notes (Turkish)."""
    rec = load(case)
    if not rec:
        rec = {"model": None, "file": None, "zones": [], "generated": {}}
    zones, gen = rec["zones"], rec["generated"]
    notes = []
    two = M2.get_record(case)
    zr = two.get("zr") if two else None
    new = {"geometry": [], "regions": [], "mrf": [], "fvoptions": [], "fvfile": None}

    # --- snappyHexMeshDict: geometry + refinementRegions (never a refinement surface)
    geo = {}
    for z in zones:
        geo[M2.side_name(z["file"]) if zr else z["file"]] = {"type": "triSurfaceMesh", "name": z["name"]}
    reg = {z["name"]: {"mode": "inside", "levels": f"((1E15 {z['level']}))"} for z in zones if z["level"] > 0}
    if os.path.isfile(os.path.join(case, SNAPPY)):
        def snappy(doc):
            _drop_entries(doc, ["geometry"], gen.get("geometry") or [], geo)
            _drop_entries(doc, ["castellatedMeshControls", "refinementRegions"], gen.get("regions") or [], reg)
            for k, v in geo.items():
                doc.set(["geometry", k], v)
            for k, v in reg.items():
                doc.set(["castellatedMeshControls", "refinementRegions", k], v)
        _edit(case, SNAPPY, snappy)
        new["geometry"], new["regions"] = list(geo), list(reg)
    elif zones:
        notes.append("snappyHexMeshDict yok: bölge STL'leri sihirbaz sözlüğü yazınca geometriye eklenir")

    # --- cellZones from the zone STLs
    cz = [z for z in zones if z["kind"] in CELLZONE_KINDS]
    if cz:
        acts = []
        for z in cz:
            acts.append({"name": z["name"] + "_cells", "type": "cellSet", "action": "new", "source": "searchableSurfaceToCell",
                         "surfaceType": "triSurfaceMesh", "surfaceName": z["file"]})
            acts.append({"name": z["name"], "type": "cellZoneSet", "action": "new", "source": "setToCellZone", "set": z["name"] + "_cells"})
        text = fd.new_file_text("topoSetDict", {"actions": acts}, location="system")
        p = os.path.join(case, TOPO)
        old = fd.read_text(p)[0] if os.path.isfile(p) else None
        if old != text:
            if old is not None:
                CS.backup(case, TOPO)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            fd.write_text(p, text)
    elif os.path.isfile(os.path.join(case, TOPO)):
        CS.backup(case, TOPO)
        os.remove(os.path.join(case, TOPO))

    # --- MRFProperties
    mrf = {}
    for z in zones:
        if z["kind"] != "mrf":
            continue
        m = z["mrf"]
        mrf["MRF_" + z["name"]] = {"cellZone": z["name"], "active": "yes", "nonRotatingPatches": "(" + " ".join(m["nonRotating"]) + ")",
                                   "origin": _vec_text(m["origin"]), "axis": _vec_text(m["axis"]), "omega": "%.8g" % m["omega"]}
    if mrf or gen.get("mrf"):
        def mrf_fn(doc):
            _drop_entries(doc, [], gen.get("mrf") or [], mrf)
            for k, v in mrf.items():
                doc.set([k], v)
        _edit(case, MRF_FILE, mrf_fn, "MRFProperties", create=mrf or None)
    new["mrf"] = list(mrf)

    # --- fvOptions: porosity_<name>
    fv_rel = FV_FILES[0] if os.path.isfile(os.path.join(case, FV_FILES[0])) else FV_FILES[1]
    por = {}
    nu_fallback = False
    for z in zones:
        if z["kind"] != "porous":
            continue
        p = z["porous"]
        nu = NU_DEFAULT
        if p["model"] == "viscous":
            nu_c = _case_nu(case, p["rho"])
            if nu_c is None:
                nu_fallback = True
            else:
                nu = nu_c
        k = porous_coeffs(p["dp"], p["U"], p["L"], p["model"], p["aniso"], p["rho"], nu)
        por["porosity_" + z["name"]] = {"type": "explicitPorositySource", "explicitPorositySourceCoeffs": {
            "selectionMode": "cellZone", "cellZone": z["name"], "type": "DarcyForchheimer",
            "d": _vec_text(k["d"], "%.6g"), "f": _vec_text(k["f"], "%.6g"),
            "coordinateSystem": {"origin": "(0 0 0)", "e1": _vec_text(p["e1"], "%.6g"), "e3": _vec_text(p["e3"], "%.6g")}}}
    if nu_fallback:
        notes.append(f"Vakada ν bulunamadı: gözenekli bölgelerin viskoz katsayısı ν = {NU_DEFAULT:g} m²/s ile hesaplandı")
    old_fv = gen.get("fvfile")
    if old_fv and old_fv != fv_rel and gen.get("fvoptions"):      # the case got the other fvOptions file meanwhile
        _edit(case, old_fv, lambda doc: _drop_entries(doc, [], gen["fvoptions"], {}))
    if por or (gen.get("fvoptions") and old_fv == fv_rel):
        def fv_fn(doc):
            _drop_entries(doc, [], gen.get("fvoptions") or [], por)
            for k, v in por.items():
                doc.set([k], v)
        _edit(case, fv_rel, fv_fn, "fvOptions", create=por or None)
    new["fvoptions"] = list(por)
    new["fvfile"] = fv_rel if por else None

    if zones or any(gen.get(k) for k in ("geometry", "regions", "mrf", "fvoptions")):
        rec["generated"] = new
        _save(case, rec)
    return notes


# ---------------------------------------------------------------------------------------------------------------------
# export / clear
def apply_package(case, pkg):
    """Write the main surface (+ the 2D record), the zone STLs, the record and the zone dictionaries.
    pkg: as check_package takes it (validated again here) → {path, file, info, zones, notes}."""
    pkg = check_package(pkg)
    rel = _write_tri(case, pkg["file"], pkg["stl"])
    if pkg["twoD"]:
        M2.set_record(case, pkg["file"], pkg["twoD"]["z0"], pkg["twoD"]["z1"])
    else:
        M2.clear_record(case)      # every 3D export from CAD ends a 2D set-up
    old = load(case)
    notes = []
    if pkg["zones"] or old:
        keep = {z["file"] for z in pkg["zones"]}
        for oz in (old or {}).get("zones", []):      # zones that left the model: their files go (backed up)
            if oz["file"] not in keep:
                _drop_file(case, oz["file"])
                _drop_file(case, M2.side_name(oz["file"]))
        for z in pkg["zones"]:
            _write_tri(case, z["file"], z["stl"])
        rec = {"model": pkg["model"], "file": pkg["file"], "zones": pkg["zones"], "generated": (old or {}).get("generated") or {}}
        _save(case, rec)
        side_copies(case)
        notes = write_dicts(case)
        if not pkg["zones"]:
            _drop_record(case)
    info = SF.read_any(CS.safe_join(case, rel)).info()
    return {"path": rel, "file": pkg["file"], "info": info, "zones": [z["name"] for z in pkg["zones"]], "notes": notes}


def clear(case):
    """A 3D multi-file or multi-region export: no zone bodies any more. Zone STLs go (backed up), generated entries are
    removed, the record is dropped → notes."""
    rec = load(case)
    if not rec:
        return []
    for z in rec["zones"]:
        _drop_file(case, z["file"])
        _drop_file(case, M2.side_name(z["file"]))
    rec["zones"] = []
    _save(case, rec)
    notes = write_dicts(case)
    _drop_record(case)
    return notes


# ---------------------------------------------------------------------------------------------------------------------
# status / job step
def zone_files(case, rec=None):
    """Zone STLs and their 2D copies present in constant/triSurface."""
    rec = rec if rec is not None else load(case)
    tri = os.path.join(case, "constant", "triSurface")
    out = []
    for z in (rec or {}).get("zones", []):
        for f in (z["file"], M2.side_name(z["file"])):
            if os.path.isfile(os.path.join(tri, f)):
                out.append(f)
    return out


def _zone_cells(case):
    """{cellZone name: cell count} of constant/polyMesh/cellZones (empty if there is none)."""
    for fn in ("cellZones", "cellZones.gz"):
        p = os.path.join(case, "constant", "polyMesh", fn)
        if os.path.isfile(p):
            try:
                return {z["name"]: int(len(z["labels"])) for z in pm.read_zones(p)}
            except Exception:  # noqa: BLE001
                return {}
    return {}


_CELLS_MEMO = {}


def _mesh_zone_cells(case):
    """{cellZone name: cell count} of the current mesh (memoised on the cellZones file), or None without a mesh."""
    pmd = os.path.join(case, "constant", "polyMesh")
    if not pm.exists(os.path.join(pmd, "owner")):
        return None
    key = None
    for fn in ("cellZones", "cellZones.gz"):
        try:
            st = os.stat(os.path.join(pmd, fn))
        except OSError:
            continue
        key = (fn, st.st_mtime_ns, st.st_size)
        break
    if key is None:
        return {}
    memo = _CELLS_MEMO.get(case)
    if not memo or memo[0] != key:
        memo = (key, _zone_cells(case))
        _CELLS_MEMO[case] = memo
    return memo[1]


def summary(case):
    """For the case summary: {files, zones: [{name, kind}], cellZones, meshZones, emptyZones, generated} or None
    without zones. cellZones: the record has MRF / porous zones (the mesh pipelines add topoSet -dict
    system/topoSetDict.cadZones); meshZones: each of them has a non-empty cellZone in the current mesh; emptyZones: those
    of them the current mesh has no cell in (the mesh panels warn after meshing: the zone has no effect)."""
    rec = load(case)
    if not rec or not rec["zones"]:
        return None
    need = [z["name"] for z in rec["zones"] if z["kind"] in CELLZONE_KINDS]
    cells = _mesh_zone_cells(case) if need else None
    empty = [n for n in need if cells.get(n, 0) <= 0] if cells is not None else []
    return {"files": zone_files(case, rec), "zones": [{"name": z["name"], "kind": z["kind"]} for z in rec["zones"]],
            "cellZones": bool(need), "meshZones": cells is not None and not empty, "emptyZones": empty,
            "generated": rec["generated"]}


def fn_check(case, spec, out):
    """Job step 'cadZonesCheck' (after topoSet): cell count of each recorded cellZone; an empty one is a warning in the
    log, the step does not fail."""
    rec = load(case)
    need = [z["name"] for z in (rec or {}).get("zones", []) if z["kind"] in CELLZONE_KINDS]
    if not need:
        out("[myFoam] Bölge kaydında cellZone yok")
        return
    cells = _zone_cells(case)
    for n in need:
        c = cells.get(n, 0)
        if c > 0:
            out(f"[myFoam] cellZone {n}: {c} hücre")
        else:
            out(f"[myFoam] UYARI: cellZone {n} boş ya da yok: bölge gövdesi mesh'in akışkan kısmında mı? (topoSet günlüğüne bakın)")
