"""
Thermal radiation through the (transparent) fluid regions of a CHT case.

Per fluid region:  none | P1 | fvDOM  (constant/<fluid>/radiationProperties). The surfaces the radiation sees get an
emissivity in constant/<fluid>/boundaryRadiationProperties (one literal entry per patch, "lookup" type; absorptivity =
emissivity, grey diffuse). An interface patch takes the emissivity of the solid behind it (material table below,
editable), an opening (inlet/outlet) is black (1.0: radiation leaves the domain there), other walls 0.9.

Fields: P1 solves the incident radiation G (MarshakRadiation on every wall), fvDOM the intensity IDefault
(greyDiffusiveRadiation). Both write the radiative wall flux qr. The interface temperature coupling takes it into
account as in the OpenFOAM tutorials (multiRegionHeaterRadiation): fluid side `qr qr`, solid side `qrNbr qr`.

Native note: keys are always literal patch names (the bundled Windows build crashes on a second regex key).
"""
from __future__ import annotations

import os
import re

import cht as CH
import foamdict as fd

MODELS = ("none", "P1", "fvDOM")
CONSTRAINT = {"empty", "symmetry", "symmetryPlane", "wedge", "cyclic", "cyclicAMI", "cyclicSlip", "processor",
              "processorCyclic", "nonConformalCyclic"}

# typical total hemispherical emissivity of the solid materials (catalog.SOLID_MATERIALS keys), as-received surfaces
SOLID_EMISSIVITY = {"aluminium": 0.05, "copper": 0.05, "steel": 0.6, "stainless": 0.3, "silicon": 0.6, "fr4": 0.9,
                    "glass": 0.9, "plastic": 0.9, "concrete": 0.9}
# surface finishes offered next to every emissivity input
FINISHES = [
    ["Alüminyum, parlak", 0.05], ["Alüminyum, eloksallı", 0.8], ["Bakır, parlak", 0.05], ["Bakır, oksitli", 0.6],
    ["Karbon çeliği", 0.6], ["Paslanmaz çelik", 0.3], ["Silisyum", 0.6], ["FR-4 (devre kartı)", 0.9], ["Cam", 0.9],
    ["Plastik", 0.9], ["Beton", 0.9], ["Mat siyah boya", 0.95], ["Kara cisim", 1.0],
]
WALL_DEFAULT = 0.9
OPEN_DEFAULT = 1.0
FIELD = {"P1": "G", "fvDOM": "IDefault"}
FIELD_BC = {"P1": "MarshakRadiation", "fvDOM": "greyDiffusiveRadiation"}


class RadError(ValueError):
    pass


def _num(v, default=None):
    if v is None:
        return default
    toks = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(v).split("]")[-1])
    try:
        return float(toks[-1]) if toks else default
    except ValueError:
        return default


def solid_emissivity(case, solid):
    """Emissivity of a solid region's surface: user value from .myfoam/cht.json, else the material default."""
    m = (CH.load_meta(case).get("regions") or {}).get(solid) or {}
    if m.get("emissivity") is not None:
        return float(m["emissivity"])
    return SOLID_EMISSIVITY.get(m.get("material") or "aluminium", WALL_DEFAULT)


# ---------------------------------------------------------------------------
# reading the current set-up
# ---------------------------------------------------------------------------

def read_model(case, region):
    """{model, absorption, nPhi, nTheta, solverFreq} of a fluid region (model 'none' without a file / when off)."""
    out = {"model": "none", "absorption": 0.0, "nPhi": 2, "nTheta": 2, "solverFreq": 1}
    p = os.path.join(case, "constant", region, "radiationProperties")
    if not os.path.exists(p):
        return out
    try:
        j = fd.load(p).to_json()
    except Exception:  # noqa
        return out
    on = str(j.get("radiation", "on")).lower() not in ("off", "false", "no")
    m = str(j.get("radiationModel", "none"))
    out["model"] = m if (on and m in MODELS) else ("none" if not on or m in ("none", "noRadiation") else m)
    c = j.get("constantAbsorptionEmissionCoeffs")
    if j.get("absorptionEmissionModel") == "constantAbsorptionEmission" and isinstance(c, dict):
        out["absorption"] = _num(c.get("absorptivity"), 0.0)
    d = j.get("fvDOMCoeffs") if isinstance(j.get("fvDOMCoeffs"), dict) else {}
    out["nPhi"] = int(_num(d.get("nPhi"), 2))
    out["nTheta"] = int(_num(d.get("nTheta"), 2))
    out["solverFreq"] = int(_num(j.get("solverFreq"), 1))
    return out


def read_emissivity(case, region):
    """{patch: emissivity} from constant/<region>/boundaryRadiationProperties (literal or pattern keys)."""
    p = os.path.join(case, "constant", region, "boundaryRadiationProperties")
    if not os.path.exists(p):
        return {}
    try:
        j = fd.load(p).to_json()
    except Exception:  # noqa
        return {}
    out = {}
    bnd = CH.region_boundary(case, region) or []
    for b in bnd:
        e = j.get(b["name"])
        if e is None:
            e = next((v for k, v in j.items() if k.startswith('"') and fd.key_matches(k, b["name"])), None)
        if isinstance(e, dict):
            v = e.get("emissivity")
            if v is None and isinstance(e.get("wallAbsorptionEmissionModel"), dict):
                v = e["wallAbsorptionEmissionModel"].get("emissivity")
            if v is not None:
                out[b["name"]] = _num(v)
    return out


def patches(case, region):
    """Radiating surfaces of a fluid region: [{patch, type, class, nbr, nbrMaterial, default}]."""
    names = CH.region_names(case)
    others = [n for n in names if n != region]
    meta = CH.load_meta(case).get("regions") or {}
    out = []
    for b in CH.region_boundary(case, region) or []:
        if b["type"] in CONSTRAINT:
            continue
        it = {"patch": b["name"], "type": b["type"]}
        if CH.is_interface(b["name"], b["type"], region, others):
            nbr = next((o for o in others if b["name"] == f"{region}_to_{o}"), None)
            it.update({"class": "interface", "nbr": nbr})
            if nbr and CH.kind_of(case, nbr) == "solid":
                it["nbrMaterial"] = (meta.get(nbr) or {}).get("material")
                it["default"] = solid_emissivity(case, nbr)
            else:
                it["default"] = WALL_DEFAULT
        elif b["type"] == "wall":
            it.update({"class": "wall", "default": WALL_DEFAULT})
        else:
            it.update({"class": "open", "default": OPEN_DEFAULT})
        out.append(it)
    return out


def status(case):
    regs = []
    zdir = CH.zero_dir(case)
    for r in CH.regions(case):
        if r["kind"] != "fluid":
            continue
        n = r["name"]
        if CH.region_boundary(case, n) is None:
            regs.append({"name": n, "split": False, **read_model(case, n), "patches": []})
            continue
        cfg = read_model(case, n)
        em = read_emissivity(case, n)
        ps = patches(case, n)
        for p in ps:
            p["emissivity"] = em.get(p["patch"], p["default"])
            p["set"] = p["patch"] in em
        warns = []
        if cfg["model"] == "P1":
            warns.append("P1 optik olarak kalın (soğurucu) ortamlar içindir. Hava gibi saydam akışkanlarda ve yüksek "
                         "yayıcılıklı ısıtılan yüzeylerde fiziksel olmayan sonuç verebilir: fvDOM kullanın ve çözümden "
                         "sonra enerji dengesini kontrol edin.")
        if cfg["model"] != "none":
            fld = FIELD.get(cfg["model"])
            if fld and not os.path.exists(os.path.join(case, zdir, n, fld)):
                warns.append(f"{zdir}/{n}/{fld} yok: ışınım ayarını yeniden uygulayın")
            adiab = _adiabatic_walls(case, n, zdir)
            if adiab:
                warns.append("Isı geçirmeyen (zeroGradient) duvarlar: " + ", ".join(adiab) +
                             " — bu duvarlara düşen ışınım ısısı modelden çıkar (enerji dengesinde 'ışınım' kaybı olarak görünür).")
        regs.append({"name": n, "split": True, **cfg, "patches": ps, "warnings": warns})
    return {"regions": regs, "models": list(MODELS), "finishes": FINISHES,
            "solidEmissivity": {r["name"]: solid_emissivity(case, r["name"]) for r in CH.regions(case) if r["kind"] == "solid"},
            "materialEmissivity": dict(SOLID_EMISSIVITY)}


def _adiabatic_walls(case, region, zdir):
    p = os.path.join(case, zdir, region, "T")
    if not os.path.exists(p):
        return []
    try:
        bf = fd.load(p).get(["boundaryField"]) or {}
    except Exception:  # noqa
        return []
    out = []
    for b in CH.region_boundary(case, region) or []:
        e = bf.get(b["name"]) if isinstance(bf, dict) else None
        if b["type"] == "wall" and isinstance(e, dict) and e.get("type") == "zeroGradient":
            out.append(b["name"])
    return out


# ---------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------

def radiation_properties(model, absorption=0.0, n_phi=2, n_theta=2, solver_freq=1):
    """solverFreq 1 by default: the wall coupling of radiation is explicit, and a heated solid whose radiative loss
    is comparable to its convective loss oscillates (limit cycle of 2*solverFreq iterations) when the radiation is
    only updated every few iterations. fvDOM iterates its rays at most 3 times per call (the SIMPLE loop continues)."""
    if model == "none":
        return {"radiation": "off", "radiationModel": "none"}
    d = {"radiation": "on", "radiationModel": model}
    if model == "fvDOM":
        d["fvDOMCoeffs"] = {"nPhi": str(int(n_phi)), "nTheta": str(int(n_theta)), "tolerance": "1e-3", "maxIter": "3"}
    d["solverFreq"] = str(int(solver_freq))
    a = float(absorption or 0)
    if a > 0:
        d["absorptionEmissionModel"] = "constantAbsorptionEmission"
        d["constantAbsorptionEmissionCoeffs"] = {"absorptivity": f"[0 -1 0 0 0 0 0] {a:g}",
                                                 "emissivity": f"[0 -1 0 0 0 0 0] {a:g}",
                                                 "E": "[1 -1 -3 0 0 0 0] 0"}
    else:
        d["absorptionEmissionModel"] = "none"
    d["scatterModel"] = "none"
    d["sootModel"] = "none"
    return d


def boundary_properties(emissivity):
    """{patch: e} -> boundaryRadiationProperties content (grey diffuse, opaque)."""
    return {p: {"type": "lookup", "emissivity": f"{float(e):g}", "absorptivity": f"{float(e):g}",
                "transmissivity": "0"} for p, e in emissivity.items()}


def radiation_field(case, region, model):
    """G (P1) / IDefault (fvDOM) of a region: the radiation BC on every boundary, constraint types kept."""
    bc = FIELD_BC[model]
    bf = {}
    for b in CH.region_boundary(case, region) or []:
        if b["type"] == "processor":
            continue
        if b["type"] in CONSTRAINT:
            bf[b["name"]] = {"type": b["type"]}
        else:
            bf[b["name"]] = {"type": bc, "T": "T", "value": "uniform 0"}
    return {"dimensions": "[1 0 -3 0 0 0 0]", "internalField": "uniform 0", "boundaryField": bf}


def qr_field(case, region):
    bf = {}
    for b in CH.region_boundary(case, region) or []:
        if b["type"] == "processor":
            continue
        bf[b["name"]] = {"type": b["type"]} if b["type"] in CONSTRAINT else {"type": "calculated", "value": "uniform 0"}
    return {"dimensions": "[1 0 -3 0 0 0 0]", "internalField": "uniform 0", "boundaryField": bf}


def _write(case, rel, obj, content, cls="dictionary", backup=None):
    p = os.path.join(case, rel)
    if os.path.exists(p) and backup:
        backup(rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text(obj, content, cls=cls, location=os.path.dirname(rel).replace("\\", "/")))


def _field_dirs(case):
    """Time directories whose fields must follow the set-up: the initial one and the latest result (a run continues
    from it with startFrom latestTime)."""
    import polymesh as pm
    dirs = [CH.zero_dir(case)]
    times = [t for t in pm.time_dirs(case) if t not in ("0", "0.orig")]
    if times:
        dirs.append(times[-1])
    return dirs


def _set_t_qr(case, tdir, region, patch, key, value, backup=None):
    """Set qr / qrNbr of a coupled temperature BC (only when the patch uses the Rad-coupled type)."""
    p = os.path.join(case, tdir, region, "T")
    if not os.path.exists(p):
        return False
    doc = fd.load(p)
    e = doc.get(["boundaryField", patch])
    if not isinstance(e, dict) or "RadCoupled" not in str(e.get("type", "")):
        return False
    if str(e.get(key, "none")) == value:
        return False
    backup and backup(f"{tdir}/{region}/T")
    doc.set(["boundaryField", patch, key], value)
    fd.save(doc)
    return True


def _solution_entries(case, region, model, backup=None):
    """Linear solver (and relaxation) of G / Ii in system/<region>/fvSolution."""
    rel = f"system/{region}/fvSolution"
    p = os.path.join(case, rel)
    if not os.path.exists(p) or model == "none":
        return False
    doc = fd.load(p)
    changed = False
    if model == "P1":
        # small enclosures are optically thin (a*L << 1): the G equation is nearly singular and needs a real solve
        g = {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.01", "maxIter": "50"}
        want = {"G": g, "GFinal": dict(g, relTol="0")}
    else:
        want = {"Ii": {"solver": "GAMG", "smoother": "symGaussSeidel", "tolerance": "1e-04", "relTol": "0",
                       "maxIter": "5", "nPostSweeps": "1"}}
    for k, v in want.items():
        if doc.get(["solvers", k]) is None:
            changed = True
            doc.set(["solvers", k], v)
    if changed:
        backup and backup(rel)
        fd.save(doc)
    return changed


def _scheme_entries(case, region, model, backup=None):
    rel = f"system/{region}/fvSchemes"
    p = os.path.join(case, rel)
    if not os.path.exists(p) or model != "fvDOM":
        return False
    doc = fd.load(p)
    if doc.get(["divSchemes", "div(Ji,Ii_h)"]) is not None:
        return False
    backup and backup(rel)
    doc.set(["divSchemes", "div(Ji,Ii_h)"], "Gauss upwind")
    fd.save(doc)
    return True


def apply(case, region, model, emissivity=None, absorption=0.0, n_phi=2, n_theta=2, solver_freq=1, backup=None):
    """Write the radiation set-up of one fluid region. emissivity: {patch: e} (missing patches keep their current
    value or get the default). Returns the list of changed files."""
    if CH.kind_of(case, region) != "fluid":
        raise RadError(f"{region} bir akışkan bölgesi değil")
    if model not in MODELS:
        raise RadError(f"Bilinmeyen ışınım modeli: {model}")
    if CH.region_boundary(case, region) is None:
        raise RadError(f"{region}: bölge mesh'i yok (önce bölgelere ayırın)")
    try:
        absorption = float(absorption or 0)
        n_phi, n_theta, solver_freq = int(n_phi or 2), int(n_theta or 2), max(1, int(solver_freq or 1))
    except (TypeError, ValueError):
        raise RadError("Sayısal ışınım ayarı geçersiz")
    if absorption < 0 or n_phi < 1 or n_theta < 1:
        raise RadError("Soğurma katsayısı ≥ 0, nPhi/nTheta ≥ 1 olmalı")
    if model == "P1" and absorption <= 0:
        raise RadError("P1 modeli soğurucu bir ortam ister: soğurma katsayısı > 0 olmalı (saydam hava için fvDOM kullanın)")
    changed = []
    _write(case, f"constant/{region}/radiationProperties", "radiationProperties",
           radiation_properties(model, absorption, n_phi, n_theta, solver_freq), backup=backup)
    changed.append(f"constant/{region}/radiationProperties")
    cur = read_emissivity(case, region)
    em = {}
    for p in patches(case, region):
        v = (emissivity or {}).get(p["patch"], cur.get(p["patch"], p["default"]))
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise RadError(f"{p['patch']}: yayıcılık sayı olmalı")
        if not 0 <= v <= 1:
            raise RadError(f"{p['patch']}: yayıcılık 0 ile 1 arasında olmalı")
        em[p["patch"]] = v
    _write(case, f"constant/{region}/boundaryRadiationProperties", "boundaryRadiationProperties",
           boundary_properties(em), backup=backup)
    changed.append(f"constant/{region}/boundaryRadiationProperties")
    changed += sync_region(case, region, model, backup=backup)
    if _solution_entries(case, region, model, backup):
        changed.append(f"system/{region}/fvSolution")
    if _scheme_entries(case, region, model, backup):
        changed.append(f"system/{region}/fvSchemes")
    return changed


def sync_region(case, region, model=None, backup=None):
    """Fields and interface couplings of one fluid region follow its radiation model."""
    model = model or read_model(case, region)["model"]
    if model not in MODELS:
        return []
    changed = []
    others = [n for n in CH.region_names(case) if n != region]
    for tdir in _field_dirs(case):
        if not os.path.isdir(os.path.join(case, tdir, region)):
            continue
        for fm, fname in FIELD.items():
            p = os.path.join(case, tdir, region, fname)
            if fm == model:
                if not _complete(p, case, region):
                    _write(case, f"{tdir}/{region}/{fname}", fname, radiation_field(case, region, model),
                           cls="volScalarField", backup=backup)
                    changed.append(f"{tdir}/{region}/{fname}")
            elif os.path.exists(p) and tdir == CH.zero_dir(case):
                backup and backup(f"{tdir}/{region}/{fname}")
                os.remove(p)
                changed.append(f"{tdir}/{region}/{fname} (silindi)")
        qp = os.path.join(case, tdir, region, "qr")
        if model != "none" and not os.path.exists(qp):
            _write(case, f"{tdir}/{region}/qr", "qr", qr_field(case, region), cls="volScalarField", backup=backup)
            changed.append(f"{tdir}/{region}/qr")
        elif model == "none" and os.path.exists(qp) and tdir == CH.zero_dir(case):
            backup and backup(f"{tdir}/{region}/qr")
            os.remove(qp)
            changed.append(f"{tdir}/{region}/qr (silindi)")
        val = "qr" if model != "none" else "none"
        for o in others:
            if _set_t_qr(case, tdir, region, f"{region}_to_{o}", "qr", val, backup):
                changed.append(f"{tdir}/{region}/T")
            if CH.kind_of(case, o) == "solid" and _set_t_qr(case, tdir, o, f"{o}_to_{region}", "qrNbr", val, backup):
                changed.append(f"{tdir}/{o}/T")
    return sorted(set(changed), key=changed.index)


def _complete(path, case, region):
    """True when a radiation field file exists and gives every wall/opening of the region a radiation boundary
    condition (fvDOM writes G with 'calculated' patches: such a file must be replaced before P1 can read it)."""
    if not os.path.exists(path):
        return False
    try:
        bf = fd.load(path).get(["boundaryField"]) or {}
    except Exception:  # noqa
        return False
    if not isinstance(bf, dict):
        return False
    for b in CH.region_boundary(case, region) or []:
        if b["type"] == "processor":
            continue
        e = bf.get(b["name"])
        if e is None:
            e = next((v for k, v in bf.items() if k.startswith('"') and fd.key_matches(k, b["name"])), None)
        if not isinstance(e, dict):
            return False
        if b["type"] not in CONSTRAINT and "Radiation" not in str(e.get("type", "")):
            return False
    return True


def sync(case, backup=None):
    """After (re-)splitting: every fluid region with a radiation model gets its fields and couplings back."""
    changed = []
    for r in CH.regions(case):
        if r["kind"] != "fluid" or CH.region_boundary(case, r["name"]) is None:
            continue
        m = read_model(case, r["name"])["model"]
        if m != "none" or os.path.exists(os.path.join(case, "constant", r["name"], "radiationProperties")):
            changed += sync_region(case, r["name"], m, backup)
    return changed
