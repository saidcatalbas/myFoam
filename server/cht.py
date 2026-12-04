"""
Conjugate heat transfer (chtMultiRegionSimpleFoam / chtMultiRegionFoam).

A multi-region case keeps one global mesh (constant/polyMesh) whose cellZones name the regions. splitMeshRegions
-cellZonesOnly turns every zone into its own mesh (constant/<region>/polyMesh) and adds the coupling patches
<a>_to_<b> (mappedWall) between neighbouring regions. Every region then has its own fields (0/<region>/),
physical properties (constant/<region>/) and numerics (system/<region>/fvSchemes, fvSolution, fvOptions);
constant/regionProperties lists the regions by kind (fluid / solid).

myFoam keeps the case files as the single source of truth. Only what OpenFOAM does not store (material preset
name, heat source power, initial temperature, which region takes the unzoned cells) lives in .myfoam/cht.json.

Region scope: the setup panels address files with region-free paths ("0/T", "system/fvSchemes"); region_path()
maps them onto the selected region ("0/heater/T", "system/heater/fvSchemes"). The browser applies the same rules
(web/js/store.js regionPath) so the dictionary cache and the server agree.
"""
from __future__ import annotations

import json
import os
import re

import catalog as C
import foamdict as fd
import polymesh as pm
import templates as T

CHT_SOLVERS = ("chtMultiRegionSimpleFoam", "chtMultiRegionFoam")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
TIME_RE = re.compile(r"^(0\.orig|[-+]?[0-9]*\.?[0-9]+([eE][-+]?[0-9]+)?)$")

# files that exist once per region (everything else in constant/ and system/ is global)
CONST_REGION = {"polyMesh", "thermophysicalProperties", "turbulenceProperties", "momentumTransport", "radiationProperties",
                "boundaryRadiationProperties", "MRFProperties", "porosityProperties", "fvOptions", "fvModels",
                "fvConstraints", "transportProperties", "physicalProperties", "combustionProperties",
                "chemistryProperties", "dynamicMeshDict", "thermophysicalTransport"}
SYS_REGION = {"fvSchemes", "fvSolution", "fvOptions", "fvConstraints", "changeDictionaryDict", "setFieldsDict"}

REST_DICT = "system/topoSetDict.cht"      # myFoam-managed: puts every unzoned cell into the "rest" region's zone
META = ".myfoam/cht.json"

SOLID_MATERIALS = C.SOLID_MATERIALS
FLUID_MATERIALS = C.CHT_FLUIDS


class ChtError(ValueError):
    pass


# ---------------------------------------------------------------------------
# regions
# ---------------------------------------------------------------------------

def is_cht_app(app):
    return app in CHT_SOLVERS


def read_props(case):
    """constant/regionProperties -> {"fluid": [...], "solid": [...]} (empty lists when the file is missing)."""
    out = {"fluid": [], "solid": []}
    p = os.path.join(case, "constant", "regionProperties")
    if not os.path.exists(p):
        return out
    try:
        txt = fd.load(p).get_text(["regions"], "") or ""
    except Exception:  # noqa
        return out
    # regions ( fluid (a b) solid (c) );
    for kind, names in re.findall(r"(\w+)\s*\(([^()]*)\)", txt):
        if kind in out:
            out[kind] += [n for n in names.split() if n]
    return out


def regions(case):
    pr = read_props(case)
    return [{"name": n, "kind": k} for k in ("fluid", "solid") for n in pr[k]]


def region_names(case):
    return [r["name"] for r in regions(case)]


def kind_of(case, region):
    pr = read_props(case)
    for k in ("fluid", "solid"):
        if region in pr[k]:
            return k
    return None


def write_props(case, fluid, solid):
    content = {"regions": "(\n    fluid       (" + " ".join(fluid) + ")\n    solid       (" + " ".join(solid) + ")\n)"}
    fd.write_text(os.path.join(case, "constant", "regionProperties"),
                  fd.new_file_text("regionProperties", content, location="constant"))


def is_multi_region(case):
    return os.path.exists(os.path.join(case, "constant", "regionProperties"))


def check_region(case, region):
    """Validate a region name coming from a request: must be listed in regionProperties (or own a mesh)."""
    if not region:
        return ""
    if not NAME_RE.match(region):
        raise ChtError(f"Geçersiz bölge adı: {region}")
    if region in region_names(case) or os.path.isdir(os.path.join(case, "constant", region, "polyMesh")):
        return region
    raise ChtError(f"Bölge bulunamadı: {region}")


def region_path(rel, region, known=()):
    """Map a case-relative path onto a region ("0/T" -> "0/heater/T"). Paths of global files and paths that already
    name a region are returned unchanged."""
    if not region or not rel:
        return rel
    parts = rel.replace("\\", "/").strip("/").split("/")
    names = set(known) | {region}
    if len(parts) >= 2 and parts[1] in names:
        return rel
    head = parts[0]
    if TIME_RE.match(head) and len(parts) >= 2:
        return "/".join([head, region] + parts[1:])
    if head == "constant" and len(parts) >= 2 and parts[1] in CONST_REGION:
        return "/".join(["constant", region] + parts[1:])
    if head == "system" and len(parts) == 2 and parts[1] in SYS_REGION:
        return "/".join(["system", region, parts[1]])
    return rel


# ---------------------------------------------------------------------------
# meta (what OpenFOAM does not store)
# ---------------------------------------------------------------------------

def load_meta(case):
    try:
        with open(os.path.join(case, META), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def save_meta(case, meta):
    p = os.path.join(case, META)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1, ensure_ascii=False)


# ---------------------------------------------------------------------------
# dictionaries
# ---------------------------------------------------------------------------

def _steady(solver):
    return solver != "chtMultiRegionFoam"


def _equiv(solver):
    """Single-region solver whose fluid numerics match a CHT fluid region."""
    return "buoyantSimpleFoam" if _steady(solver) else "buoyantPimpleFoam"


def solid_thermo(material):
    m = dict(SOLID_MATERIALS.get(material) or SOLID_MATERIALS["aluminium"])
    if isinstance(material, dict):
        m.update(material)
    return {
        "thermoType": {"type": "heSolidThermo", "mixture": "pureMixture", "transport": "constIso", "thermo": "hConst",
                       "equationOfState": "rhoConst", "specie": "specie", "energy": "sensibleEnthalpy"},
        "mixture": {"specie": {"molWeight": T.fmt(m.get("molWeight", 50))},
                    "transport": {"kappa": T.fmt(m["kappa"])},
                    "thermodynamics": {"Hf": "0", "Cp": T.fmt(m["Cp"])},
                    "equationOfState": {"rho": T.fmt(m["rho"])}},
    }


def fluid_thermo(material):
    return T.thermophysical(material if material in FLUID_MATERIALS else "air")


def fluid_schemes(solver, sim, model, preset="balanced"):
    d = T.fv_schemes(_equiv(solver), sim, model, preset)
    d.setdefault("divSchemes", {})["div(phid,p)"] = "Gauss upwind"
    return d


def fluid_solution(solver, sim, model):
    d = T.fv_solution(_equiv(solver), sim, model, "h")
    d.pop("potentialFlow", None)
    d.get("solvers", {}).pop("Phi", None)
    if _steady(solver):
        algo = d.get("SIMPLE", {})
        algo["momentumPredictor"] = "yes"         # forced convection is the common CHT case
        d["relaxationFactors"] = {"fields": {"rho": "1", "p_rgh": "0.7"},
                                  "equations": {"U": "0.5", "h": "0.7", '".*"': "0.7"}}
    return d


def solid_schemes(solver):
    return {"ddtSchemes": {"default": "steadyState" if _steady(solver) else "Euler"},
            "gradSchemes": {"default": "Gauss linear"},
            "divSchemes": {"default": "none"},
            "laplacianSchemes": {"default": "Gauss linear corrected"},
            "interpolationSchemes": {"default": "linear"},
            "snGradSchemes": {"default": "corrected"}}


def solid_solution(solver):
    d = {"solvers": {"h": {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-06", "relTol": "0.1"},
                     "hFinal": {"$h": "", "tolerance": "1e-06", "relTol": "0"}}}
    if _steady(solver):
        d["SIMPLE"] = {"nNonOrthogonalCorrectors": "0"}
        d["relaxationFactors"] = {"equations": {"h": "1"}}
    else:
        d["PIMPLE"] = {"nNonOrthogonalCorrectors": "0"}
    return d


def root_schemes():
    # the solver reads the global (region0) numerics too: empty, but every sub-dictionary must be present
    return {k: {} for k in ("ddtSchemes", "gradSchemes", "divSchemes", "laplacianSchemes", "interpolationSchemes",
                            "snGradSchemes")}


def root_solution(solver):
    return {} if _steady(solver) else {"PIMPLE": {"nOuterCorrectors": "1"}}


def heat_source(region, power):
    """Total heat (W) released uniformly in a region (system/<region>/fvOptions)."""
    return {f"{region}_heatSource": {"type": "scalarSemiImplicitSource", "active": "true", "selectionMode": "all",
                                     "volumeMode": "absolute", "sources": {"h": f"({T.fmt(power)} 0)"}}}


def control_dict(solver, regs, opts=None):
    o = opts or {}
    d = {"application": solver, "startFrom": "latestTime", "startTime": "0", "stopAt": "endTime"}
    if _steady(solver):
        d.update({"endTime": o.get("endTime", "1000"), "deltaT": "1", "writeControl": "timeStep",
                  "writeInterval": o.get("writeInterval", "100")})
    else:
        d.update({"endTime": o.get("endTime", "10"), "deltaT": o.get("deltaT", "0.001"), "writeControl": "adjustable",
                  "writeInterval": o.get("writeInterval", "1"), "adjustTimeStep": "yes", "maxCo": "0.6",
                  "maxDi": "10", "maxDeltaT": "1"})
    d.update({"purgeWrite": "0", "writeFormat": "binary", "writePrecision": "8", "writeCompression": "off",
              "timeFormat": "general", "timePrecision": "6", "runTimeModifiable": "true"})
    d["functions"] = monitor_functions(solver, regs, o.get("sim", "RAS"), o.get("model", "kOmegaSST"))
    return d


def monitor_functions(solver, regs, sim="RAS", model="kOmegaSST"):
    """Residuals and min/max temperature per region (postProcessing/<name>/<region>/...)."""
    funcs = {}
    for r in regs:
        n, k = r["name"], r["kind"]
        if k == "fluid":
            tf = [f for f in T.turb_fields(sim, model) if f not in ("nut",)] if sim != "laminar" else []
            fields = ["U", "p_rgh", "h"] + tf
        else:
            fields = ["h"]
        funcs[f"myFoamResiduals_{n}"] = {"type": "solverInfo", "libs": "(utilityFunctionObjects)", "region": n,
                                         "fields": "(" + " ".join(fields) + ")", "writeResidualFields": "no"}
        funcs[f"myFoamT_{n}"] = {"type": "fieldMinMax", "libs": "(fieldFunctionObjects)", "region": n, "fields": "(T)",
                                 "location": "true", "log": "true", "writeControl": "timeStep", "writeInterval": "1"}
    return funcs


def region_fields(kind, sim="laminar", model=None):
    if kind == "solid":
        return ["T", "p"]
    return T.solver_fields("buoyantSimpleFoam", sim, model)


def sim_model(case, region):
    """simulationType / model of a fluid region (laminar when the file is missing)."""
    try:
        tp = fd.load(os.path.join(case, "constant", region, "turbulenceProperties")).to_json()
        sim = tp.get("simulationType", "laminar")
        model = (tp.get("RAS") or {}).get("RASModel") or (tp.get("LES") or {}).get("LESModel")
        return sim, model
    except Exception:  # noqa
        return "laminar", None


# ---------------------------------------------------------------------------
# boundary conditions
# ---------------------------------------------------------------------------

def coupled_T(kind, params=None):
    p = params or {}
    d = {"type": "compressible::turbulentTemperatureRadCoupledMixed", "Tnbr": "T",
         "kappaMethod": "solidThermo" if kind == "solid" else "fluidThermo", "qr": "none", "qrNbr": "none",
         "value": "$internalField"}
    t, k = str(p.get("thicknessLayers") or "").strip(), str(p.get("kappaLayers") or "").strip()
    if t and k:
        d["thicknessLayers"] = f"({t})"
        d["kappaLayers"] = f"({k})"
    return d


def bc(kind, role, field, params=None, sim="laminar", model=None, wall="wallFunction"):
    """BC of `field` on a patch with `role` in a region of `kind`."""
    p = dict(params or {})
    if role in ("symmetry",):
        return {"type": "symmetryPlane"}
    if role in ("empty", "wedge"):
        return {"type": role}
    if role == "chtInterface":
        if field == "T":
            return coupled_T(kind, p)
        if kind == "solid":
            return {"type": "calculated", "value": "$internalField"}
        return T.bc_for_role("wall", field, "buoy", p, sim, model, wall)
    if kind == "solid":
        if field != "T":
            return {"type": "calculated", "value": "$internalField"}
        Tv = T.fmt(T.fnum(p.get("T", 300), 300))
        if role == "solidFixedT":
            return {"type": "fixedValue", "value": f"uniform {Tv}"}
        if role == "solidHeatFlux":
            return {"type": "externalWallHeatFluxTemperature", "mode": "flux", "kappaMethod": "solidThermo",
                    "q": f"uniform {T.fmt(T.fnum(p.get('q', 1000), 1000))}", "value": "$internalField"}
        if role == "solidConvection":
            return {"type": "externalWallHeatFluxTemperature", "mode": "coefficient", "kappaMethod": "solidThermo",
                    "h": f"uniform {T.fmt(T.fnum(p.get('h', 10), 10))}",
                    "Ta": f"constant {T.fmt(T.fnum(p.get('Ta', 300), 300))}", "value": "$internalField"}
        return {"type": "zeroGradient"}
    return T.bc_for_role(role, field, "buoy", p, sim, model, wall)


def is_interface(name, ptype, region, others):
    if ptype in ("mappedWall", "mappedPatch"):
        return True
    return any(name == f"{region}_to_{o}" for o in others)


def guess_role(kind, name, ptype, region="", others=()):
    if region and is_interface(name, ptype, region, others):
        return "chtInterface"
    if kind == "solid":
        r = T.guess_role(name, ptype)
        return r if r in ("symmetry", "empty", "wedge") else "solidAdiabatic"
    return T.guess_role(name, ptype, "wall")


# ---------------------------------------------------------------------------
# case generation
# ---------------------------------------------------------------------------

def _w(case, rel, obj, content, written, overwrite=True, cls="dictionary"):
    p = os.path.join(case, rel)
    if os.path.exists(p) and not overwrite:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text(obj, content, cls=cls, location=os.path.dirname(rel)))
    written.append(rel)


def normalise_regions(items):
    """Validate the region list of a request: [{name, kind, material?, T0?, power?}]."""
    out, seen = [], set()
    for r in items or []:
        name = str(r.get("name", "")).strip()
        kind = r.get("kind")
        if not NAME_RE.match(name):
            raise ChtError(f"Geçersiz bölge adı: '{name}' (harf ile başlamalı; harf, rakam, _)")
        if name in seen:
            raise ChtError(f"Bölge adı iki kez kullanılmış: {name}")
        if name in ("region0", "polyMesh", "triSurface") or name in CONST_REGION:
            raise ChtError(f"'{name}' bölge adı olarak kullanılamaz")
        if kind not in ("fluid", "solid"):
            raise ChtError(f"{name}: tür 'fluid' ya da 'solid' olmalı")
        seen.add(name)
        mat = r.get("material") or ("air" if kind == "fluid" else "aluminium")
        if kind == "fluid" and mat not in FLUID_MATERIALS:
            raise ChtError(f"{name}: bilinmeyen akışkan '{mat}'")
        if kind == "solid" and mat not in SOLID_MATERIALS and mat != "custom":
            raise ChtError(f"{name}: bilinmeyen malzeme '{mat}'")
        item = {"name": name, "kind": kind, "material": mat, "T0": T.fnum(r.get("T0", 300), 300),
                "power": T.fnum(r.get("power", 0), 0)}
        pt = r.get("point")
        if isinstance(pt, str) and pt.strip():
            pt = T.parse_vec(pt, None)
        if pt:
            if len(pt) != 3:
                raise ChtError(f"{name}: nokta üç bileşenli olmalı (x y z)")
            item["point"] = [float(x) for x in pt]
        out.append(item)
    if not out:
        raise ChtError("En az bir bölge gerekli")
    return out


def write_region(case, solver, r, sim, model, preset="balanced", overwrite=False, written=None, backup=None):
    """Create (or, with overwrite, regenerate) the per-region dictionaries of one region."""
    written = [] if written is None else written
    n, k = r["name"], r["kind"]

    def put(rel, obj, content, force=False):
        p = os.path.join(case, rel)
        if os.path.exists(p) and backup and (overwrite or force):
            backup(rel)
        _w(case, rel, obj, content, written, overwrite=overwrite or force)

    if k == "fluid":
        put(f"constant/{n}/thermophysicalProperties", "thermophysicalProperties", fluid_thermo(r.get("material")),
            force=r.get("materialChanged", False))
        put(f"constant/{n}/turbulenceProperties", "turbulenceProperties", T.turbulence_properties(sim, model))
        put(f"system/{n}/fvSchemes", "fvSchemes", fluid_schemes(solver, sim, model, preset))
        put(f"system/{n}/fvSolution", "fvSolution", fluid_solution(solver, sim, model))
    else:
        mat = r.get("material")
        if mat == "custom":
            mat = r.get("props") or "aluminium"
        put(f"constant/{n}/thermophysicalProperties", "thermophysicalProperties", solid_thermo(mat),
            force=r.get("materialChanged", False))
        put(f"system/{n}/fvSchemes", "fvSchemes", solid_schemes(solver))
        put(f"system/{n}/fvSolution", "fvSolution", solid_solution(solver))
    set_heat_source(case, n, r.get("power", 0), backup)
    return written


def set_heat_source(case, region, power, backup=None):
    """Write/remove the myFoam heat source entry in system/<region>/fvOptions (other entries are kept)."""
    rel = f"system/{region}/fvOptions"
    p = os.path.join(case, rel)
    key = f"{region}_heatSource"
    if not power:
        if os.path.exists(p):
            doc = fd.load(p)
            if doc.get([key]) is not None:
                backup and backup(rel)
                doc.delete([key])
                fd.save(doc)
        return
    if os.path.exists(p):
        backup and backup(rel)
        doc = fd.load(p)
        doc.set([key], heat_source(region, power)[key])
        fd.save(doc)
    else:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd.write_text(p, fd.new_file_text("fvOptions", heat_source(region, power), location=f"system/{region}"))


def rest_topo_dict(rest, zoned):
    """topoSet actions that put every cell outside the other regions' zones into cellZone `rest`."""
    acts = [{"name": "myFoamRest", "type": "cellSet", "action": "new", "source": "boxToCell",
             "box": "(-1e30 -1e30 -1e30) (1e30 1e30 1e30)"}]
    if zoned:
        acts.append({"name": "myFoamRest", "type": "cellSet", "action": "subtract", "source": "zoneToCell",
                     "zones": "(" + " ".join(zoned) + ")"})
    acts.append({"name": rest, "type": "cellZoneSet", "action": "new", "source": "setToCellZone", "set": "myFoamRest"})
    return {"actions": acts}


def write_rest_dict(case, regs, rest):
    p = os.path.join(case, REST_DICT)
    if not rest:
        if os.path.exists(p):
            os.remove(p)
        return
    others = [r["name"] for r in regs if r["name"] != rest]
    fd.write_text(p, fd.new_file_text("topoSetDict", rest_topo_dict(rest, others), location="system"))


def write_case(case, solver, regs, sim="RAS", model="kOmegaSST", preset="balanced", rest=None, gravity="(0 -9.81 0)",
               np_=4, box=None, solid_boxes=None):
    """New CHT case. box: background blockMesh {min,max,cells,patches}; solid_boxes: {region: (min, max)} cellZones
    made by topoSet from boxes (quick 'block in a channel' set-ups)."""
    regs = normalise_regions(regs)
    written = []
    _w(case, "system/controlDict", "controlDict", control_dict(solver, regs, {"sim": sim, "model": model}), written)
    _w(case, "system/fvSchemes", "fvSchemes", root_schemes(), written)
    _w(case, "system/fvSolution", "fvSolution", root_solution(solver), written)
    _w(case, "system/decomposeParDict", "decomposeParDict", T.decompose_dict(np_), written)
    _w(case, "constant/g", "g", {"dimensions": "[0 1 -2 0 0 0 0]", "value": gravity}, written,
       cls="uniformDimensionedVectorField")
    write_props(case, [r["name"] for r in regs if r["kind"] == "fluid"], [r["name"] for r in regs if r["kind"] == "solid"])
    written.append("constant/regionProperties")
    for r in regs:
        write_region(case, solver, r, sim, model, preset, overwrite=True, written=written)
    if rest is None:
        rest = next((r["name"] for r in regs if r["kind"] == "fluid"), None)
    write_rest_dict(case, regs, rest)
    if box:
        bm = T.block_mesh_box(box["min"], box["max"], box["cells"], box.get("patches"))
        _w(case, "system/blockMeshDict", "blockMeshDict", bm, written)
    if solid_boxes:
        acts = []
        for name, (mn, mx) in solid_boxes.items():
            acts.append({"name": name, "type": "cellZoneSet", "action": "new", "source": "boxToCell",
                         "box": f"{T.vec(mn)} {T.vec(mx)}"})
        _w(case, "system/topoSetDict", "topoSetDict", {"actions": acts}, written)
    save_meta(case, {"rest": rest, "regions": {r["name"]: _meta_item(r) for r in regs}})
    os.makedirs(os.path.join(case, "0"), exist_ok=True)
    return written


def update_regions(case, solver, items, rest=None, backup=None, preset="balanced"):
    """Apply an edited region list to an existing case: regionProperties, per-region dictionaries of new regions,
    material / heat source changes. Files of removed regions are kept (only regionProperties forgets them)."""
    regs = normalise_regions(items)
    meta = load_meta(case)
    old = meta.get("regions") or {}
    known = {r["name"]: r["kind"] for r in regions(case)}
    written = []
    backup and os.path.exists(os.path.join(case, "constant/regionProperties")) and backup("constant/regionProperties")
    write_props(case, [r["name"] for r in regs if r["kind"] == "fluid"], [r["name"] for r in regs if r["kind"] == "solid"])
    for r in regs:
        prev = old.get(r["name"]) or {}
        r["materialChanged"] = bool(prev) and prev.get("material") != r["material"] and r["material"] != "custom"
        fresh = r["name"] not in known or known[r["name"]] != r["kind"]
        sim, model = sim_model(case, r["name"]) if not fresh else ("RAS", "kOmegaSST")
        if fresh and r["kind"] == "fluid":
            r["materialChanged"] = True
        write_region(case, solver, r, sim, model, preset, overwrite=fresh, written=written, backup=backup)
    if rest is None:
        rest = meta.get("rest")
    if rest and rest not in [r["name"] for r in regs]:
        rest = None
    write_rest_dict(case, regs, rest)
    meta.update({"rest": rest, "regions": {r["name"]: _meta_item(r) for r in regs}})
    save_meta(case, meta)
    sp = os.path.join(case, "system", "snappyHexMeshDict")
    if os.path.exists(sp) and any(r.get("point") for r in regs):
        backup and backup("system/snappyHexMeshDict")
        doc = fd.load(sp)
        apply_locations(doc, meta)
        fd.save(doc)
        written.append("system/snappyHexMeshDict")
    # the monitors follow the region list
    cdp = os.path.join(case, "system", "controlDict")
    if os.path.exists(cdp):
        sync_monitors(case, regs)
    return written


def _meta_item(r):
    m = {"material": r["material"], "T0": r["T0"], "power": r["power"]}
    if r.get("point"):
        m["point"] = r["point"]
    return m


def locations(meta):
    """[(point, region)] of the regions that have a snappyHexMesh seed point."""
    return [(v["point"], n) for n, v in (meta.get("regions") or {}).items() if v.get("point")]


def apply_locations(doc_or_dict, meta):
    """Multi-region snappyHexMesh: one seed point per region (locationsInMesh); every cell reachable from a point
    becomes part of that region's cellZone, the surfaces between them become the interfaces."""
    locs = locations(meta)
    if not locs:
        return False
    txt = "(\n" + "\n".join(f"        ({T.vec(p)} {n})" for p, n in locs) + "\n    )"
    if isinstance(doc_or_dict, dict):
        cmc = doc_or_dict.setdefault("castellatedMeshControls", {})
        cmc.pop("locationInMesh", None)
        cmc["locationsInMesh"] = txt
        cmc["allowFreeStandingZoneFaces"] = "false"
        return True
    doc = doc_or_dict
    if doc.get(["castellatedMeshControls", "locationInMesh"]) is not None:
        doc.delete(["castellatedMeshControls", "locationInMesh"])
    doc.set(["castellatedMeshControls", "locationsInMesh"], txt)
    doc.set(["castellatedMeshControls", "allowFreeStandingZoneFaces"], "false")
    return True


def sync_monitors(case, regs=None):
    regs = regs or regions(case)
    cdp = os.path.join(case, "system", "controlDict")
    doc = fd.load(cdp)
    funcs = doc.get(["functions"])
    funcs = funcs if isinstance(funcs, dict) else {}
    keep = {k: v for k, v in funcs.items() if not (k.startswith("myFoamResiduals_") or k.startswith("myFoamT_"))}
    fluid = next((r["name"] for r in regs if r["kind"] == "fluid"), None)
    sim, model = sim_model(case, fluid) if fluid else ("laminar", None)
    app = doc.get_text(["application"], "chtMultiRegionSimpleFoam")
    keep.update(monitor_functions(app, regs, sim, model))
    if not funcs:
        doc.set(["functions"], keep)
    else:
        for k in list(funcs):
            if k not in keep:
                doc.delete(["functions", k])
        for k, v in keep.items():
            doc.set(["functions", k], v)
    fd.save(doc)


def switch_solver(case, solver, backup=None, preset="balanced"):
    """chtMultiRegionSimpleFoam <-> chtMultiRegionFoam: time block and the numerics of every region."""
    changed = []
    cdp = os.path.join(case, "system", "controlDict")
    if os.path.exists(cdp):
        backup and backup("system/controlDict")
        doc = fd.load(cdp)
        doc.set(["application"], solver)
        new = control_dict(solver, [])
        for k in ("endTime", "deltaT", "writeControl", "writeInterval", "adjustTimeStep", "maxCo", "maxDi", "maxDeltaT"):
            if k in new:
                doc.set([k], new[k])
            elif doc.get([k]) is not None:
                doc.delete([k])
        fd.save(doc)
        changed.append("system/controlDict")
    for rel, content in (("system/fvSchemes", root_schemes()), ("system/fvSolution", root_solution(solver))):
        backup and os.path.exists(os.path.join(case, rel)) and backup(rel)
        fd.write_text(os.path.join(case, rel), fd.new_file_text(os.path.basename(rel), content, location="system"))
        changed.append(rel)
    for r in regions(case):
        sim, model = sim_model(case, r["name"])
        for rel, gen in ((f"system/{r['name']}/fvSchemes", lambda: fluid_schemes(solver, sim, model, preset)
                          if r["kind"] == "fluid" else solid_schemes(solver)),
                         (f"system/{r['name']}/fvSolution", lambda: fluid_solution(solver, sim, model)
                          if r["kind"] == "fluid" else solid_solution(solver))):
            p = os.path.join(case, rel)
            backup and os.path.exists(p) and backup(rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            fd.write_text(p, fd.new_file_text(os.path.basename(rel), gen(), location=os.path.dirname(rel)))
            changed.append(rel)
    return changed


def set_turbulence(case, region, sim, model, backup=None, preset="balanced"):
    """Turbulence model of one fluid region: turbulenceProperties, numerics, fields added/removed."""
    if kind_of(case, region) != "fluid":
        raise ChtError(f"{region} bir akışkan bölgesi değil")
    app = _app(case)
    changed = []
    for rel, obj, content in ((f"constant/{region}/turbulenceProperties", "turbulenceProperties", T.turbulence_properties(sim, model)),
                              (f"system/{region}/fvSchemes", "fvSchemes", fluid_schemes(app, sim, model, preset)),
                              (f"system/{region}/fvSolution", "fvSolution", fluid_solution(app, sim, model))):
        p = os.path.join(case, rel)
        backup and os.path.exists(p) and backup(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd.write_text(p, fd.new_file_text(obj, content, location=os.path.dirname(rel)))
        changed.append(rel)
    res = setup_fields(case, only=[region], prune=True, backup=backup)
    sync_monitors(case)
    return {"changed": changed, "fields": res}


def _app(case):
    try:
        return fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"], "chtMultiRegionSimpleFoam")
    except Exception:  # noqa
        return "chtMultiRegionSimpleFoam"


# ---------------------------------------------------------------------------
# fields after splitMeshRegions
# ---------------------------------------------------------------------------

def zero_dir(case):
    return "0" if os.path.isdir(os.path.join(case, "0")) or not os.path.isdir(os.path.join(case, "0.orig")) else "0.orig"


def region_boundary(case, region):
    p = os.path.join(case, "constant", region, "polyMesh", "boundary")
    if not os.path.exists(p):
        return None
    return pm.read_boundary(p)


def setup_fields(case, only=None, prune=False, backup=None, roles=None, params=None):
    """Create/complete 0/<region>/ fields of every split region. Existing BCs are kept; missing patches get the
    interface coupling (mapped patches) or a role guessed from the name. prune: drop turbulence fields the
    region's model no longer needs."""
    zdir = zero_dir(case)
    regs = regions(case)
    names = [r["name"] for r in regs]
    meta = (load_meta(case).get("regions") or {})
    report = {}
    for r in regs:
        n, k = r["name"], r["kind"]
        if only and n not in only:
            continue
        bnd = region_boundary(case, n)
        if bnd is None:
            report[n] = {"skipped": "mesh yok (splitMeshRegions çalıştırılmadı)"}
            continue
        others = [x for x in names if x != n]
        sim, model = sim_model(case, n) if k == "fluid" else ("laminar", None)
        fields = region_fields(k, sim, model)
        T0 = T.fmt((meta.get(n) or {}).get("T0", 300))
        created, completed, removed = [], [], []
        ddir = os.path.join(case, zdir, n)
        os.makedirs(ddir, exist_ok=True)
        rroles = (roles or {}).get(n) or {}
        rparams = (params or {}).get(n) or {}
        for f in fields:
            fp = os.path.join(ddir, f)
            if os.path.exists(fp):
                doc = fd.load(fp)
                bf = doc.get(["boundaryField"]) or {}
                bf = bf if isinstance(bf, dict) else {}
                ops = []
                for b in bnd:
                    if b["type"] == "processor":
                        continue
                    if b["name"] in bf or any(fd.key_matches(kk, b["name"]) for kk in bf if kk.startswith('"')):
                        continue
                    ops.append({"op": "set", "path": ["boundaryField", b["name"]],
                                "value": _patch_bc(k, b, f, n, others, sim, model, rroles, rparams)})
                if ops:
                    backup and backup(f"{zdir}/{n}/{f}")
                    doc.apply(ops)
                    fd.save(doc)
                    completed.append(f)
                continue
            bf = {}
            for b in bnd:
                if b["type"] == "processor":
                    continue
                bf[b["name"]] = _patch_bc(k, b, f, n, others, sim, model, rroles, rparams)
            spec = T.field_spec(f, "buoy")
            internal = spec["internal"]
            if f == "T":
                internal = f"uniform {T0}"
            elif f in ("k", "epsilon", "omega", "nuTilda"):
                tv = T.turbulence_values(1.0, 0.05, 0.01)
                internal = f"uniform {T.fmt(tv[f])}"
            content = {"dimensions": spec["dims"], "internalField": internal, "boundaryField": bf}
            fd.write_text(fp, fd.new_file_text(f, content, cls=spec["class"], location=f"{zdir}/{n}"))
            created.append(f)
        if prune:
            want = set(fields)
            for f in os.listdir(ddir):
                if f in ("k", "epsilon", "omega", "nut", "nuTilda", "alphat", "v2", "f", "ReThetat", "gammaInt",
                         "kl", "kt", "R") and f not in want:
                    backup and backup(f"{zdir}/{n}/{f}")
                    os.remove(os.path.join(ddir, f))
                    removed.append(f)
        report[n] = {"created": created, "completed": completed, "removed": removed}
    # radiation (fluid regions with a radiation model): G / IDefault / qr and the qr coupling of the interfaces
    import cht_radiation as RAD     # lazy: cht_radiation imports this module
    for rel in RAD.sync(case, backup):
        parts = rel.split()[0].split("/")
        if len(parts) >= 3 and parts[1] in report and "created" in report[parts[1]] and not rel.endswith("(silindi)"):
            lst = report[parts[1]]["created" if parts[2] in ("G", "IDefault", "qr") else "completed"]
            if parts[2] not in lst:
                lst.append(parts[2])
    return report


def _patch_bc(kind, b, field, region, others, sim, model, roles, params):
    if b["type"] in C.CONSTRAINT_TYPES and not b["type"].startswith("mapped"):
        return {"type": b["type"]}
    role = roles.get(b["name"]) or guess_role(kind, b["name"], b["type"], region, others)
    return bc(kind, role, field, params.get(b["name"]), sim, model)


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def status(case, mesh_zones=None, global_cells=None):
    """Everything the regions panel shows. mesh_zones: [{name, n}] cellZones of the global mesh (from the caller's
    mesh cache), global_cells: nCells of the global mesh."""
    regs = regions(case)
    meta = load_meta(case)
    rmeta = meta.get("regions") or {}
    rest = meta.get("rest")
    zones = {z["name"]: z["n"] for z in (mesh_zones or [])}
    gmesh = os.path.join(case, "constant", "polyMesh", "owner")
    gtime = pm.mtime(gmesh) if pm.exists(gmesh) else None
    zdir = zero_dir(case)
    out_regs = []
    split_all = bool(regs)
    stale = False
    for r in regs:
        n = r["name"]
        own = os.path.join(case, "constant", n, "polyMesh", "owner")
        has_mesh = pm.exists(own)
        split_all = split_all and has_mesh
        if has_mesh and gtime and pm.mtime(own) + 1 < gtime:
            stale = True
        bnd = region_boundary(case, n) if has_mesh else None
        others = [x["name"] for x in regs if x["name"] != n]
        m = rmeta.get(n) or {}
        info = {"name": n, "kind": r["kind"], "material": m.get("material"), "T0": m.get("T0", 300),
                "power": m.get("power", 0), "point": m.get("point"), "zoneCells": zones.get(n), "split": has_mesh,
                "source": "zone" if n in zones else ("rest" if n == rest else "none"),
                "patches": [b["name"] for b in bnd or [] if b["type"] != "processor"],
                "interfaces": [b["name"] for b in bnd or [] if is_interface(b["name"], b["type"], n, others)],
                "fields": sorted(f for f in os.listdir(os.path.join(case, zdir, n)))
                if os.path.isdir(os.path.join(case, zdir, n)) else []}
        info["materialLabel"] = (SOLID_MATERIALS.get(info["material"], {}).get("label")
                                 if r["kind"] == "solid" else FLUID_MATERIALS.get(info["material"]))
        out_regs.append(info)
    zoned = sum(zones.get(r["name"], 0) for r in regs)
    unzoned = None
    if global_cells is not None and zones:
        unzoned = max(0, int(global_cells) - sum(zones.values()))
    elif global_cells is not None:
        unzoned = int(global_cells)
    issues = []
    if regs and not split_all and gtime:
        missing = [r["name"] for r in out_regs if r["source"] == "none"]
        if missing:
            issues.append({"severity": "warn", "text": "Mesh'te hücre bölgesi (cellZone) olmayan bölgeler: " + ", ".join(missing)})
    if stale:
        issues.append({"severity": "warn", "text": "Genel mesh, bölge mesh'lerinden yeni: bölgelere yeniden ayırın."})
    return {"cht": True, "regions": out_regs, "zones": [{"name": k, "n": v} for k, v in zones.items()],
            "rest": rest, "unzoned": unzoned, "zonedCells": zoned, "globalMesh": bool(gtime),
            "split": split_all, "stale": stale, "issues": issues, "splitSteps": split_steps(case, regs, rest),
            "materials": {"solid": {k: v["label"] for k, v in SOLID_MATERIALS.items()}, "fluid": dict(FLUID_MATERIALS)}}


def validate(case):
    """Pre-flight issues of a multi-region case (replaces the single-region field/BC checks)."""
    from diagnose import issue   # diagnose -> templates -> ...: imported lazily, never at module load
    out = []
    add = out.append
    regs = regions(case)
    if not regs:
        add(issue("cht-no-regions", "error", "Bölge tanımı yok",
                  "constant/regionProperties yok ya da boş. CHT çözücüsü hangi bölgelerin akışkan, hangilerinin katı "
                  "olduğunu bu dosyadan okur.", {"stage": "setup", "panel": "regions"},
                  fixes=[{"label": "Bölgeler paneline git", "kind": "navigate", "panel": "regions"}]))
        return out
    if not os.path.exists(os.path.join(case, "constant", "g")) and any(r["kind"] == "fluid" for r in regs):
        add(issue("cht-no-g", "error", "constant/g yok", "Akışkan bölgeleri yerçekimi vektörünü constant/g dosyasından okur "
                  "(kaldırma kuvveti istenmiyorsa (0 0 0) yazın).", {"stage": "setup", "panel": "physics", "file": "constant/g"},
                  fixes=[{"label": "Fizik paneline git", "kind": "navigate", "panel": "physics"}]))
    gmesh = pm.exists(os.path.join(case, "constant", "polyMesh", "owner"))
    zdir = zero_dir(case)
    names = [r["name"] for r in regs]
    not_split = [r["name"] for r in regs if not pm.exists(os.path.join(case, "constant", r["name"], "polyMesh", "owner"))]
    if not_split:
        if gmesh:
            add(issue("cht-not-split", "error", "Mesh bölgelere ayrılmamış",
                      f"Şu bölgelerin mesh'i yok: {', '.join(not_split)}. Genel mesh'teki hücre bölgeleri (cellZone) "
                      "splitMeshRegions ile ayrı mesh'lere bölünmeli.", {"stage": "mesh", "panel": "regions"},
                      fixes=[{"label": "Bölgelere ayır", "kind": "run", "steps": split_steps(case, regs)},
                             {"label": "Bölgeler paneline git", "kind": "navigate", "panel": "regions"}]))
        else:
            add(issue("no-mesh", "error", "Mesh yok", "Önce genel mesh'i oluşturun (blockMesh / snappyHexMesh), sonra bölgelere ayırın.",
                      {"stage": "mesh", "panel": "mesh"}))
    st = status(case)
    if st["stale"]:
        add(issue("cht-stale", "warning", "Bölge mesh'leri eski",
                  "Genel mesh bölgeler ayrıldıktan sonra yeniden oluşturulmuş; çözücü eski bölge mesh'lerini kullanır.",
                  {"stage": "mesh", "panel": "regions"},
                  fixes=[{"label": "Yeniden bölgelere ayır", "kind": "run", "steps": split_steps(case, regs)}]))
    need_fields = False
    for r in regs:
        n, k = r["name"], r["kind"]
        files = [f"constant/{n}/thermophysicalProperties", f"system/{n}/fvSchemes", f"system/{n}/fvSolution"]
        if k == "fluid":
            files.append(f"constant/{n}/turbulenceProperties")
        for rel in files:
            p = os.path.join(case, rel)
            if not os.path.exists(p) or os.path.getsize(p) == 0:
                fix = ({"label": "Şablondan oluştur", "kind": "action", "action": "regenerate", "what": rel}
                       if rel.startswith("system/") else {"label": "Bölgeler paneline git", "kind": "navigate", "panel": "regions"})
                add(issue("cht-missing-file", "error", f"{n}: {rel} yok", f"{rel} olmadan {n} bölgesi çözülemez.",
                          {"stage": "setup", "panel": "regions", "file": rel, "region": n}, fixes=[fix]))
                continue
            try:
                d = fd.load(p)
                if d.errors:
                    add(issue("syntax", "error", f"Sözdizimi hatası: {rel}", d.errors[0]["message"],
                              {"stage": "setup", "panel": "files", "file": rel, "line": d.errors[0]["line"]}))
            except Exception as e:  # noqa
                add(issue("syntax", "error", f"Okunamadı: {rel}", str(e), {"stage": "setup", "panel": "files", "file": rel}))
        bnd = region_boundary(case, n)
        if bnd is None:
            continue
        if k == "fluid":
            import cht_radiation as RAD     # lazy: cht_radiation imports this module
            rmod = RAD.read_model(case, n)["model"]
            if rmod in RAD.FIELD:
                fld = RAD.FIELD[rmod]
                for f, ok in ((fld, RAD._complete(os.path.join(case, zdir, n, fld), case, n)),
                              ("qr", os.path.exists(os.path.join(case, zdir, n, "qr")))):
                    if not ok:
                        need_fields = True
                        add(issue("cht-missing-field", "error", f"{n}: ışınım alanı eksik ya da eksik koşullu: {f}",
                                  f"{rmod} ışınım modeli {zdir}/{n}/{f} dosyasını her sınırda ışınım koşuluyla ister.",
                                  {"stage": "setup", "panel": "regions", "file": f"{zdir}/{n}/{f}", "region": n,
                                   "field": f}))
        sim, model = sim_model(case, n) if k == "fluid" else ("laminar", None)
        others = [x for x in names if x != n]
        for f in region_fields(k, sim, model):
            rel = f"{zdir}/{n}/{f}"
            p = os.path.join(case, rel)
            if not os.path.exists(p):
                need_fields = True
                add(issue("cht-missing-field", "error", f"{n}: başlangıç alanı eksik: {f}", f"{rel} yok.",
                          {"stage": "setup", "panel": "boundary", "file": rel, "region": n, "field": f}))
                continue
            try:
                bf = fd.load(p).get(["boundaryField"]) or {}
            except Exception:  # noqa
                continue
            bf = bf if isinstance(bf, dict) else {}
            for b in bnd:
                if b["type"] == "processor":
                    continue
                e = bf.get(b["name"])
                if e is None:
                    e = next((v for kk, v in bf.items() if fd.key_matches(kk, b["name"])), None)
                if e is None:
                    need_fields = True
                    add(issue("cht-missing-bc", "error", f"{n}: '{b['name']}' için {f} sınır koşulu yok",
                              f"{rel} içinde {b['name']} yaması tanımlı değil.",
                              {"stage": "setup", "panel": "boundary", "file": rel, "region": n, "patch": b["name"], "field": f}))
                elif f == "T" and is_interface(b["name"], b["type"], n, others) and isinstance(e, dict) \
                        and "Coupled" not in str(e.get("type", "")):
                    add(issue("cht-uncoupled", "warning", f"{n}: arayüz {b['name']} ısıl olarak bağlı değil",
                              f"T sınır koşulu {e.get('type')}; bölgeler arası ısı geçişi için "
                              "compressible::turbulentTemperatureRadCoupledMixed olmalı.",
                              {"stage": "setup", "panel": "boundary", "file": rel, "region": n, "patch": b["name"], "field": "T"}))
    if need_fields:
        for i in out:
            if i["id"] in ("cht-missing-field", "cht-missing-bc") and not i["fixes"]:
                i["fixes"] = [{"label": "Eksik alan/koşulları oluştur", "kind": "action", "action": "chtFields"}]
    return out


def split_steps(case, regs=None, rest=None):
    """Pipeline that turns the zoned global mesh into region meshes and completes the region fields."""
    regs = regs if regs is not None else regions(case)
    if rest is None:
        rest = load_meta(case).get("rest")
    steps = []
    if rest and os.path.exists(os.path.join(case, REST_DICT)):
        steps.append({"app": "topoSet", "args": ["-dict", REST_DICT], "name": f"{rest}: bölgesiz hücreler"})
    steps.append({"app": "splitMeshRegions", "args": ["-cellZonesOnly", "-overwrite"]})
    steps.append({"fn": "chtFields", "name": "bölge alanları ve arayüz koşulları"})
    return steps
