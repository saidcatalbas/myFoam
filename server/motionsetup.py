"""Moving-mesh set-up of an existing case (constant/dynamicMeshDict) for the "Hareketli mesh" section of the Physics
panel: read the current motion (solid body rotation / oscillation of a cellZone, overset zone motion, mesh
deformation…), and write a solid-body motion back. Plain functions; the routes are in ext_motion.py.
"""
from __future__ import annotations

import math
import os
import re

import numpy as np

import foamdict as fd
import polymesh as pm

DICT = "constant/dynamicMeshDict"

# solvers of OpenFOAM v2606 that construct a dynamicFvMesh (mesh motion is read from constant/dynamicMeshDict)
DYNAMIC_APPS = {
    "pimpleFoam", "overPimpleDyMFoam", "overSimpleFoam", "rhoPimpleFoam", "overRhoPimpleDyMFoam", "rhoCentralFoam",
    "sonicDyMFoam", "buoyantPimpleFoam", "overBuoyantPimpleDyMFoam", "buoyantBoussinesqPimpleFoam", "interFoam",
    "overInterDyMFoam", "interIsoFoam", "multiphaseInterFoam", "compressibleInterDyMFoam", "compressibleInterIsoFoam",
    "overCompressibleInterDyMFoam", "interPhaseChangeDyMFoam", "overInterPhaseChangeDyMFoam", "cavitatingDyMFoam",
    "icoReactingMultiphaseInterFoam", "interCondensatingEvaporatingFoam", "potentialFreeSurfaceDyMFoam", "XiDyMFoam",
    "PDRFoam", "DPMDyMFoam", "kinematicParcelFoam", "reactingParcelFoam", "sprayDyMFoam",
    "uncoupledKinematicParcelDyMFoam", "solidFoam", "moveDynamicMesh"}

# solid-body motion functions offered in the form: coefficient -> kind
FUNCTIONS = {
    "rotatingMotion": {"origin": "vector", "axis": "vector", "omega": "scalar"},
    "oscillatingRotatingMotion": {"origin": "vector", "amplitude": "vector", "omega": "scalar"},
    "oscillatingLinearMotion": {"amplitude": "vector", "omega": "scalar"},
    "linearMotion": {"velocity": "vector"},
}

NAME_RE = re.compile(r"^[A-Za-z_][\w.\-]*$")


class MotionError(Exception):
    pass


def _num(s):
    try:
        return float(str(s).strip().split()[-1].rstrip(";"))
    except (ValueError, IndexError):
        return None


def _vec(s):
    xs = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(s or ""))
    return [float(x) for x in xs[-3:]] if len(xs) >= 3 else None


def _fmt(x):
    x = float(x)
    if x == int(x) and abs(x) < 1e12:
        return str(int(x))
    return f"{x:.12g}"


def _fvec(v):
    return "(" + " ".join(_fmt(x) for x in v) + ")"


def _motion_entry(d):
    """{function, coeffs{key: text}, parsed{…}} of a dictionary holding a solidBodyMotionFunction (flat or *Coeffs)."""
    fn = str(d.get("solidBodyMotionFunction") or "")
    co = d.get(fn + "Coeffs") if isinstance(d.get(fn + "Coeffs"), dict) else d
    coeffs = {k: co.get(k) for k in FUNCTIONS.get(fn, {}) if k in co}
    if fn not in FUNCTIONS:
        coeffs = {k: v for k, v in co.items() if isinstance(v, str) and k not in ("solidBodyMotionFunction", "cellZone",
                                                                               "cellSet", "motionSolver", "solver")}
    parsed = {}
    for k, kind in FUNCTIONS.get(fn, {}).items():
        parsed[k] = _vec(coeffs.get(k)) if kind == "vector" else _num(coeffs.get(k))
    if fn in ("rotatingMotion",) and parsed.get("omega") is not None:
        parsed["rpm"] = parsed["omega"] * 60 / (2 * math.pi)
    if fn in ("oscillatingLinearMotion", "oscillatingRotatingMotion") and parsed.get("omega") is not None:
        parsed["freq"] = parsed["omega"] / (2 * math.pi)
    return {"function": fn, "coeffs": coeffs, "parsed": parsed}


def zones_info(mesh):
    """cellZones of the (static) mesh with cell count, centroid and bounding box (for the rotation origin/axis)."""
    out = []
    p = os.path.join(mesh.dir, "cellZones")
    if not pm.exists(p):
        return out
    try:
        zs = pm.read_zones(p)
    except Exception:  # noqa
        return out
    cc = mesh.cell_centres() if zs else None
    for z in zs:
        lab = z["labels"]
        e = {"name": z["name"], "nCells": int(len(lab))}
        if len(lab):
            P = cc[lab]
            e["centre"] = [float(x) for x in P.mean(0)]
            e["min"] = [float(x) for x in P.min(0)]
            e["max"] = [float(x) for x in P.max(0)]
        out.append(e)
    return out


def axis_2d(mesh):
    """Normal of a 2D (one cell thick, empty front/back) mesh: the natural rotation axis; None for 3D meshes."""
    if not mesh.is2D():
        return None
    lo, hi = mesh.bounds()
    ext = np.array(hi) - np.array(lo)
    k = int(np.argmin(ext))
    ax = [0.0, 0.0, 0.0]
    ax[k] = 1.0
    return ax


def read_state(case, mesh=None, app=None, steady=None):
    path = os.path.join(case, *DICT.split("/"))
    st = {"exists": os.path.isfile(path), "kind": "none", "app": app, "steady": steady,
          "dynamicApp": bool(app in DYNAMIC_APPS) if app else None, "zones": [], "entries": []}
    if mesh is not None:
        st["cellZones"] = zones_info(mesh)
        st["axis2D"] = axis_2d(mesh)
        st["patches"] = [{"name": b["name"], "type": b["type"], "nFaces": b["nFaces"],
                          **({"neighbourPatch": b["neighbourPatch"]} if b.get("neighbourPatch") else {})}
                         for b in mesh.boundary if b["type"] in ("cyclicAMI", "cyclicACMI", "overset", "wall")]
    if not st["exists"]:
        return st
    try:
        d = fd.load(path).to_json()
    except Exception as e:  # noqa
        st.update(kind="error", error=str(e))
        return st
    dyn = str(d.get("dynamicFvMesh") or "")
    solver = str(d.get("motionSolver") or d.get("solver") or "")
    st.update(dynamicFvMesh=dyn, motionSolver=solver)
    if dyn in ("", "staticFvMesh"):
        st["kind"] = "none"
        return st
    st["overset"] = dyn == "dynamicOversetFvMesh"
    if solver == "solidBody":
        sub = d.get("solidBodyCoeffs") if isinstance(d.get("solidBodyCoeffs"), dict) else d
        e = _motion_entry(sub)
        e["zone"] = str(sub.get("cellZone") or "") if str(sub.get("cellZone") or "") != "none" else ""
        st["entries"] = [e]
        st["kind"] = "overset" if st["overset"] else "solidBody"
    elif solver == "multiSolidBodyMotionSolver":
        co = d.get("multiSolidBodyMotionSolverCoeffs") or {}
        for zname, zd in (co.items() if isinstance(co, dict) else []):
            if isinstance(zd, dict):
                e = _motion_entry(zd)
                e["zone"] = zname
                st["entries"].append(e)
        st["kind"] = "overset" if st["overset"] else "multiSolidBody"
    elif solver.startswith(("displacement", "velocity")) or solver in ("multiDisplacement",):
        st["kind"] = "overset-deform" if st["overset"] else "deform"
        st["diffusivity"] = d.get("diffusivity") or (d.get(solver + "Coeffs") or {}).get("diffusivity")
        st["moving"] = _point_patches(case)
    elif solver in ("sixDoFRigidBodyMotion", "rigidBodyMotion"):
        st["kind"] = "sixDoF"
        co = d.get(solver + "Coeffs") if isinstance(d.get(solver + "Coeffs"), dict) else d
        st["sixDoF"] = {k: co.get(k) for k in ("mass", "centreOfMass", "momentOfInertia", "patches", "innerDistance",
                                                "outerDistance") if k in co}
    elif dyn == "dynamicRefineFvMesh":
        st["kind"] = "refine"
    else:
        st["kind"] = "other"
    return st


def _point_patches(case):
    """Prescribed point motion (0/pointDisplacement): patches whose displacement is not a plain zero value."""
    out = []
    for zdir in ("0", "0.orig"):
        p = os.path.join(case, zdir, "pointDisplacement")
        if not os.path.isfile(p):
            continue
        try:
            bf = fd.load(p).to_json().get("boundaryField") or {}
        except Exception:  # noqa
            return out
        for name, e in bf.items():
            if not isinstance(e, dict):
                continue
            t = str(e.get("type") or "")
            if t in ("empty", "zeroGradient", "slip", "symmetryPlane", "overset", "cyclicAMI", "calculated"):
                continue
            if t in ("fixedValue", "uniformFixedValue") and re.fullmatch(r"\s*(uniform\s*)?\(0 0 0\)\s*",
                                                                          str(e.get("value") or e.get("uniformValue") or "")):
                continue
            item = {"patch": name, "type": t}
            for k in ("amplitude", "omega", "uniformValue", "value"):
                if k in e and isinstance(e[k], str):
                    item[k] = e[k]
            out.append(item)
        break
    return out


def _coeff_text(fn, spec):
    """Coefficient texts of a motion function from the form values (rpm / freq / vectors)."""
    def vec(key, label, nonzero=False):
        v = _vec(spec.get(key))
        if v is None:
            raise MotionError(f"{label}: üç bileşenli vektör girin, ör. (0 0 1)")
        if nonzero and not any(abs(x) > 0 for x in v):
            raise MotionError(f"{label} sıfır olamaz")
        return _fvec(v)

    def scal(x, label):
        try:
            x = float(x)
        except (TypeError, ValueError):
            raise MotionError(f"{label}: sayı girin")
        if not math.isfinite(x):
            raise MotionError(f"{label}: geçersiz sayı")
        return x

    if fn == "rotatingMotion":
        rpm = scal(spec.get("rpm"), "Devir hızı")
        return {"origin": vec("origin", "Dönme merkezi"), "axis": vec("axis", "Dönme ekseni", True),
                "omega": _fmt(round(rpm * 2 * math.pi / 60, 8))}
    if fn == "oscillatingRotatingMotion":
        f = scal(spec.get("freq"), "Frekans")
        return {"origin": vec("origin", "Dönme merkezi"), "amplitude": vec("amplitude", "Açı genliği"),
                "omega": _fmt(round(2 * math.pi * f, 8))}
    if fn == "oscillatingLinearMotion":
        f = scal(spec.get("freq"), "Frekans")
        return {"amplitude": vec("amplitude", "Genlik"), "omega": _fmt(round(2 * math.pi * f, 8))}
    if fn == "linearMotion":
        return {"velocity": vec("velocity", "Hız")}
    raise MotionError(f"Bilinmeyen hareket fonksiyonu: {fn}")


def build_text(case, spec, state=None, mesh=None):
    """New dynamicMeshDict text for spec = {mode: none|solidBody|overset, zone, function, origin, axis, rpm, freq,
    amplitude, velocity}. Overset keeps the motion of the other zones."""
    mode = spec.get("mode") or "solidBody"
    if mode == "none":
        return fd.new_file_text("dynamicMeshDict", "dynamicFvMesh   staticFvMesh;", location="constant")
    fn = spec.get("function") or "rotatingMotion"
    if fn not in FUNCTIONS:
        raise MotionError(f"Bilinmeyen hareket fonksiyonu: {fn}")
    zone = str(spec.get("zone") or "").strip()
    if zone and not NAME_RE.match(zone):
        raise MotionError(f"Geçersiz bölge adı: {zone}")
    if zone and mesh is not None:
        names = [z["name"] for z in zones_info(mesh)]
        if zone not in names:
            raise MotionError(f"'{zone}' adlı cellZone yok (mevcut: {', '.join(names) or 'hiç yok'}). "
                              f"Bölgeler panelinden oluşturun.")
    co = _coeff_text(fn, spec)
    if mode == "overset":
        if not zone:
            raise MotionError("Bindirmeli mesh'te hareket eden bölge (cellZone) seçilmeli")
        state = state or read_state(case)
        coeffs = {}
        for e in state.get("entries") or []:
            if e["zone"] != zone and e["function"]:
                coeffs[e["zone"]] = {"solidBodyMotionFunction": e["function"], e["function"] + "Coeffs": dict(e["coeffs"])}
        coeffs[zone] = {"solidBodyMotionFunction": fn, fn + "Coeffs": co}
        content = {"dynamicFvMesh": "dynamicOversetFvMesh", "motionSolverLibs": "(fvMotionSolvers)",
                   "solver": "multiSolidBodyMotionSolver", "multiSolidBodyMotionSolverCoeffs": coeffs}
        return fd.new_file_text("dynamicMeshDict", content, location="constant")
    content = {"dynamicFvMesh": "dynamicMotionSolverFvMesh", "motionSolverLibs": "(fvMotionSolvers)",
               "motionSolver": "solidBody"}
    if zone:
        content["cellZone"] = zone
    content["solidBodyMotionFunction"] = fn
    content[fn + "Coeffs"] = co
    note = ("// myFoam: katı cisim hareketi" + (f" — '{zone}' hücre bölgesi" if zone else " — tüm mesh") +
            (f"; {float(spec.get('rpm')):g} dev/dk" if fn == "rotatingMotion" else "") + "\n")
    return fd.new_file_text("dynamicMeshDict", content, location="constant").replace(
        "dynamicFvMesh ", note + "dynamicFvMesh ", 1)
